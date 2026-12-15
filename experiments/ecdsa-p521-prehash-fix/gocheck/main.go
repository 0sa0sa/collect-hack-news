// gocheck: Go standard library crypto/ecdsa (FIPS 186-5 bits2int) as the
// reference for P-521 prehash signatures. No third-party modules.
//
//	gocheck verify <pub.hex> <sigs.tsv> <out.json>  verify Rust's signatures
//	gocheck sign <out.tsv>                          sign with Go's own throwaway key
package main

import (
	"bufio"
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"math/big"
	"os"
	"strconv"
	"strings"
)

var lengths = []int{64, 66, 72, 128}

func must[T any](v T, err error) T {
	if err != nil {
		fmt.Fprintln(os.Stderr, "error:", err)
		os.Exit(1)
	}
	return v
}

func unhex(s string) []byte { return must(hex.DecodeString(s)) }

type count struct {
	Len      int `json:"len"`
	Accepted int `json:"accepted"`
	Total    int `json:"total"`
}

func verify(pubPath, sigPath, out string) {
	raw := strings.TrimSpace(string(must(os.ReadFile(pubPath))))
	pub := must(ecdsa.ParseUncompressedPublicKey(elliptic.P521(), unhex(raw)))
	byLen := map[int]*count{}
	f := must(os.Open(sigPath))
	sc := bufio.NewScanner(f)
	sc.Buffer(make([]byte, 1<<20), 1<<20)
	for sc.Scan() {
		p := strings.Split(sc.Text(), "\t")
		n := must(strconv.Atoi(p[0]))
		r := new(big.Int).SetBytes(unhex(p[2]))
		s := new(big.Int).SetBytes(unhex(p[3]))
		c := byLen[n]
		if c == nil {
			c = &count{Len: n}
			byLen[n] = c
		}
		c.Total++
		if ecdsa.Verify(pub, unhex(p[1]), r, s) {
			c.Accepted++
		}
	}
	res := []count{}
	fmt.Printf("%6s %14s\n", "bytes", "Go accepted")
	for _, n := range lengths {
		c := byLen[n]
		fmt.Printf("%6d %9d/%d  (%.1f%%)\n", n, c.Accepted, c.Total, 100*float64(c.Accepted)/float64(c.Total))
		res = append(res, *c)
	}
	doc := map[string]any{"verifier": "go", "signer": "rust", "by_length": res}
	os.WriteFile(out, append(must(json.Marshal(doc)), '\n'), 0o644)
}

func sign(out string) {
	key := must(ecdsa.GenerateKey(elliptic.P521(), rand.Reader)) // throwaway, never written
	var b strings.Builder
	fmt.Fprintf(&b, "pub\t%x\n", must(key.PublicKey.Bytes()))
	for _, n := range lengths {
		for i := 0; i < 1000; i++ {
			h := make([]byte, n)
			rand.Read(h)
			r, s := must2(ecdsa.Sign(rand.Reader, key, h))
			fmt.Fprintf(&b, "%d\t%x\t%x\t%x\n", n, h, r.FillBytes(make([]byte, 66)), s.FillBytes(make([]byte, 66)))
		}
	}
	must(0, os.WriteFile(out, []byte(b.String()), 0o644))
	fmt.Printf("Go signed %d prehashes (64/66/72/128 B x 1000) -> %s\n", 4000, out)
}

func must2(r, s *big.Int, err error) (*big.Int, *big.Int) {
	if err != nil {
		fmt.Fprintln(os.Stderr, "error:", err)
		os.Exit(1)
	}
	return r, s
}

func main() {
	if len(os.Args) == 5 && os.Args[1] == "verify" {
		verify(os.Args[2], os.Args[3], os.Args[4])
	} else if len(os.Args) == 3 && os.Args[1] == "sign" {
		sign(os.Args[2])
	} else {
		fmt.Fprintln(os.Stderr, "usage: gocheck verify <pub.hex> <sigs.tsv> <out.json> | gocheck sign <out.tsv>")
		os.Exit(2)
	}
}
