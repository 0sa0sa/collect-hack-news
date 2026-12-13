// pack-go (after): packs a model folder into a torrent `info` dictionary
// following the Canonical Packing Standard v1 and prints both infohashes.
//
//	pack-go <folder>    hybrid (v1+v2) info, btih and btmh
//	pack-go --golden    the standard's offline test vector
package main

import (
	"bytes"
	"crypto/sha1"
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"sort"
	"strings"
)

const block = 16384

type file struct {
	parts []string
	size  int64
	open  func() (io.ReadCloser, error)
}

// collect lists every regular file under root (symlinks followed), skipping a
// top-level .pad directory, sorted by raw UTF-8 bytes one path component at a
// time: a/b comes before a.txt.
func collect(root string) ([]file, error) {
	var files []file
	err := filepath.WalkDir(root, func(p string, d os.DirEntry, err error) error {
		if err != nil {
			return err
		}
		rel, _ := filepath.Rel(root, p)
		if d.IsDir() {
			if rel == ".pad" {
				return filepath.SkipDir
			}
			return nil
		}
		st, err := os.Stat(p)
		if err != nil || st.IsDir() {
			return err
		}
		files = append(files, file{strings.Split(filepath.ToSlash(rel), "/"), st.Size(),
			func() (io.ReadCloser, error) { return os.Open(p) }})
		return nil
	})
	sort.Slice(files, func(i, j int) bool { return lessParts(files[i].parts, files[j].parts) })
	return files, err
}

func lessParts(a, b []string) bool {
	for k := 0; k < len(a) && k < len(b); k++ {
		if a[k] != b[k] {
			return a[k] < b[k] // Go compares strings bytewise
		}
	}
	return len(a) < len(b)
}

// pieceLength depends on the total size alone: 256 KiB up to 256 MiB.
func pieceLength(total int64) int64 {
	exp := 18
	for exp < 26 && float64(total)/float64(int64(1)<<exp) > 2000 {
		exp++
	}
	for float64(total)/float64(int64(1)<<exp) > 57000 && exp < 28 {
		exp++
	}
	return 1 << exp
}

func merkle(nodes [][]byte, pad []byte) []byte {
	n := 1
	for n < len(nodes) {
		n *= 2
	}
	layer := append([][]byte{}, nodes...)
	for len(layer) < n {
		layer = append(layer, pad)
	}
	for len(layer) > 1 {
		next := make([][]byte, 0, len(layer)/2)
		for i := 0; i < len(layer); i += 2 {
			h := sha256.Sum256(append(append([]byte{}, layer[i]...), layer[i+1]...))
			next = append(next, h[:])
		}
		layer = next
	}
	return layer[0]
}

// v1 hashes one stream (files + zero padding) in plen chunks.
type v1 struct {
	plen   int64
	buf    []byte
	pieces []byte
}

func (h *v1) write(p []byte) {
	h.buf = append(h.buf, p...)
	for int64(len(h.buf)) >= h.plen {
		s := sha1.Sum(h.buf[:h.plen])
		h.pieces = append(h.pieces, s[:]...)
		h.buf = h.buf[h.plen:]
	}
}

func (h *v1) flush() {
	if len(h.buf) > 0 {
		s := sha1.Sum(h.buf)
		h.pieces = append(h.pieces, s[:]...)
		h.buf = nil
	}
}

func build(name string, files []file) (map[string]any, error) {
	var total int64
	for _, f := range files {
		total += f.size
	}
	plen := pieceLength(total)
	perPiece := int(plen / block)
	zero := make([]byte, 32)
	zeros := make([][]byte, perPiece)
	for i := range zeros {
		zeros[i] = zero
	}
	piecePad := merkle(zeros, zero)

	h := &v1{plen: plen}
	list := []any{}
	tree := map[string]any{}
	for idx, f := range files {
		r, err := f.open()
		if err != nil {
			return nil, err
		}
		var leaves [][]byte
		buf := make([]byte, block)
		for {
			n, err := io.ReadFull(r, buf)
			if n > 0 {
				h.write(buf[:n])
				s := sha256.Sum256(buf[:n])
				leaves = append(leaves, s[:])
			}
			if err == io.EOF || err == io.ErrUnexpectedEOF {
				break
			}
			if err != nil {
				return nil, err
			}
		}
		r.Close()
		leaf := map[string]any{"length": f.size}
		switch {
		case f.size == 0:
		case f.size <= plen:
			leaf["pieces root"] = merkle(leaves, zero)
		default:
			var roots [][]byte
			for i := 0; i < len(leaves); i += perPiece {
				end := min(i+perPiece, len(leaves))
				part := append([][]byte{}, leaves[i:end]...)
				for len(part) < perPiece {
					part = append(part, zero)
				}
				roots = append(roots, merkle(part, zero))
			}
			leaf["pieces root"] = merkle(roots, piecePad)
		}
		node := tree
		for _, p := range f.parts {
			child, ok := node[p].(map[string]any)
			if !ok {
				child = map[string]any{}
				node[p] = child
			}
			node = child
		}
		node[""] = leaf
		list = append(list, map[string]any{"length": f.size, "path": strs(f.parts)})
		if len(files) > 1 {
			if pad := (plen - f.size%plen) % plen; pad > 0 {
				h.write(make([]byte, pad))
				list = append(list, map[string]any{"attr": "p", "length": pad,
					"path": strs([]string{".pad", fmt.Sprintf("%d-%d", idx+1, pad)})})
			}
		}
	}
	h.flush()
	return map[string]any{"file tree": tree, "files": list, "meta version": int64(2),
		"name": name, "piece length": plen, "pieces": h.pieces}, nil
}

func strs(s []string) []any {
	out := make([]any, len(s))
	for i, v := range s {
		out[i] = v
	}
	return out
}

// bencode writes dictionary keys sorted by raw bytes.
func bencode(w *bytes.Buffer, v any) {
	switch x := v.(type) {
	case int64:
		fmt.Fprintf(w, "i%de", x)
	case int:
		fmt.Fprintf(w, "i%de", x)
	case string:
		fmt.Fprintf(w, "%d:%s", len(x), x)
	case []byte:
		fmt.Fprintf(w, "%d:", len(x))
		w.Write(x)
	case []any:
		w.WriteByte('l')
		for _, e := range x {
			bencode(w, e)
		}
		w.WriteByte('e')
	case map[string]any:
		keys := make([]string, 0, len(x))
		for k := range x {
			keys = append(keys, k)
		}
		sort.Strings(keys)
		w.WriteByte('d')
		for _, k := range keys {
			bencode(w, k)
			bencode(w, x[k])
		}
		w.WriteByte('e')
	default:
		panic(fmt.Sprintf("cannot bencode %T", v))
	}
}

func mem(parts []string, data []byte) file {
	return file{parts, int64(len(data)), func() (io.ReadCloser, error) { return io.NopCloser(bytes.NewReader(data)), nil }}
}

func main() {
	if len(os.Args) != 2 {
		fmt.Fprintln(os.Stderr, "usage: pack-go <folder> | --golden")
		os.Exit(2)
	}
	var name string
	var files []file
	var err error
	if os.Args[1] == "--golden" {
		name = "golden"
		files = []file{mem([]string{"a", "b"}, bytes.Repeat([]byte("x"), 16385)), mem([]string{"a.txt"}, []byte("hello"))}
	} else {
		root, _ := filepath.Abs(os.Args[1])
		name = filepath.Base(root)
		files, err = collect(root)
	}
	if err == nil && len(files) == 0 {
		err = fmt.Errorf("no files")
	}
	var info map[string]any
	if err == nil {
		info, err = build(name, files)
	}
	if err != nil {
		fmt.Fprintln(os.Stderr, "pack-go:", err)
		os.Exit(1)
	}
	var enc bytes.Buffer
	bencode(&enc, info)
	v1sum, v2sum := sha1.Sum(enc.Bytes()), sha256.Sum256(enc.Bytes())
	pads := len(info["files"].([]any)) - len(files)
	fmt.Printf("pack-go  layout=hybrid files=%d pads=%d piece=%dKiB info=%dB\n", len(files), pads, info["piece length"].(int64)/1024, enc.Len())
	fmt.Printf("  btih %s\n  btmh %s\n", hex.EncodeToString(v1sum[:]), hex.EncodeToString(v2sum[:]))
}
