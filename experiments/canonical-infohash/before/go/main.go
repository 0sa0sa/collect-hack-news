// pack-go (before): packs a model folder into a classic v1 torrent `info`
// dictionary the way many creators do, and prints its infohash.
//
//	pack-go <folder>    v1-only info, btih
//	pack-go --golden    the standard's offline test vector
package main

import (
	"bytes"
	"crypto/sha1"
	"encoding/hex"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"sort"
	"strings"
)

type file struct {
	parts []string
	size  int64
	open  func() (io.ReadCloser, error)
}

// collect lists every regular file under root (symlinks followed), skipping a
// top-level .pad directory, sorted by the joined path string.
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
	sort.Slice(files, func(i, j int) bool {
		return strings.Join(files[i].parts, "/") < strings.Join(files[j].parts, "/")
	})
	return files, err
}

// pieceLength aims at about 1500 pieces: 16 KiB up to 16 MiB.
func pieceLength(total int64) int64 {
	plen := int64(16 * 1024)
	for plen < 16<<20 && total/plen > 1500 {
		plen *= 2
	}
	return plen
}

// v1 hashes all files as one stream in plen chunks.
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
	h := &v1{plen: plen}
	list := []any{}
	for _, f := range files {
		r, err := f.open()
		if err != nil {
			return nil, err
		}
		_, err = io.Copy(writerFunc(h.write), r)
		r.Close()
		if err != nil {
			return nil, err
		}
		list = append(list, map[string]any{"length": f.size, "path": strs(f.parts)})
	}
	h.flush()
	return map[string]any{"files": list, "name": name, "piece length": plen, "pieces": h.pieces}, nil
}

type writerFunc func([]byte)

func (w writerFunc) Write(p []byte) (int, error) { w(p); return len(p), nil }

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
	v1sum := sha1.Sum(enc.Bytes())
	fmt.Printf("pack-go  layout=v1 files=%d pads=0 piece=%dKiB info=%dB\n", len(files), info["piece length"].(int64)/1024, enc.Len())
	fmt.Printf("  btih %s\n  btmh -\n", hex.EncodeToString(v1sum[:]))
}
