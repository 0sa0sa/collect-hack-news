package supplicant

// Added by the experiment (not part of vibe-supplicant): feeds the published
// vectors and the reference's random cases ($CASES, from ref/ref.py) to the
// supplicant's own unexported functions and writes the tally to $RESULT.

import (
	"bytes"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"net"
	"os"
	"sort"
	"strings"
	"testing"
	"time"
)

type extTally struct {
	Total    int      `json:"total"`
	Match    int      `json:"match"`
	Mismatch []string `json:"mismatch"`
}

func extHex(t *testing.T, s string) []byte {
	t.Helper()
	b, err := hex.DecodeString(s)
	if err != nil {
		t.Fatal(err)
	}
	return b
}

func extLoad(t *testing.T) map[string]json.RawMessage {
	t.Helper()
	path := os.Getenv("CASES")
	if path == "" {
		t.Fatal("CASES is not set: the experiment harness must say where cases.json is")
	}
	b, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	var all map[string]json.RawMessage
	if err := json.Unmarshal(b, &all); err != nil {
		t.Fatal(err)
	}
	return all
}

func extWrite(t *testing.T, name string, v any) {
	t.Helper()
	b, _ := json.MarshalIndent(v, "", " ")
	if run := os.Getenv("RUN"); run != "" {
		name = strings.Replace(name, ".json", "-run"+run+".json", 1)
	}
	if err := os.WriteFile(os.Getenv("RESULT_DIR")+"/"+name, b, 0o644); err != nil {
		t.Fatal(err)
	}
}

func TestVecCheckVectors(t *testing.T) {
	all := extLoad(t)
	var vectors []map[string]any
	if err := json.Unmarshal(all["vectors"], &vectors); err != nil {
		t.Fatal(err)
	}
	var cases map[string][]map[string]any
	if err := json.Unmarshal(all["cases"], &cases); err != nil {
		t.Fatal(err)
	}
	s := func(m map[string]any, k string) []byte { return extHex(t, m[k].(string)) }
	tally := map[string]*extTally{}
	check := func(group, id string, got, want []byte) {
		if tally[group] == nil {
			tally[group] = &extTally{Mismatch: []string{}}
		}
		tl := tally[group]
		tl.Total++
		if bytes.Equal(got, want) {
			tl.Match++
			return
		}
		tl.Mismatch = append(tl.Mismatch, fmt.Sprintf("%s: got %x want %x", id, got, want))
		t.Errorf("MISMATCH %s %s", group, id)
	}

	// Published vectors (IEEE 802.11 Annex J, RFC 6070, RFC 4493, RFC 3394).
	for i, v := range vectors {
		id := fmt.Sprintf("%d %s", i, v["source"])
		want := s(v, "want")
		switch v["kind"] {
		case "pmk":
			got, err := pmkFromPassphrase(string(s(v, "passphrase")), string(s(v, "ssid")))
			if err != nil {
				got = []byte("error: " + err.Error())
			} else {
				got = got[:len(want)]
			}
			check("published", id, got, want)
		case "prf":
			check("published", id, prf(s(v, "key"), string(s(v, "label")), s(v, "data"), int(v["n"].(float64))), want)
		case "cmac":
			got := aesCMAC(s(v, "key"), s(v, "msg"))
			check("published", id, got[:], want)
		case "unwrap":
			got, err := aesKeyUnwrap(s(v, "kek"), s(v, "wrapped"))
			if err != nil {
				got = []byte("error: " + err.Error())
			}
			check("published", id, got, want)
		default:
			t.Fatalf("unknown vector kind %v", v["kind"])
		}
	}

	// Random cases whose expected values come from Python/OpenSSL.
	for i, c := range cases["pmk"] {
		got, err := pmkFromPassphrase(string(s(c, "passphrase")), string(s(c, "ssid")))
		if err != nil {
			got = []byte("error: " + err.Error())
		}
		check("pmk", fmt.Sprint(i), got, s(c, "want"))
	}
	for i, c := range cases["prf"] {
		check("prf", fmt.Sprint(i), prf(s(c, "key"), string(s(c, "label")), s(c, "data"), int(c["n"].(float64))), s(c, "want"))
	}
	for i, c := range cases["kdf"] {
		check("kdf", fmt.Sprint(i), kdfSHA256(s(c, "key"), string(s(c, "label")), s(c, "data"), int(c["n"].(float64))), s(c, "want"))
	}
	for i, c := range cases["ptk"] {
		a := akmPSK
		if c["akm"] == "SAE" {
			a = akmSAE
		}
		p := derivePTK(a, s(c, "pmk"), net.HardwareAddr(s(c, "aa")), net.HardwareAddr(s(c, "spa")),
			[nonceLen]byte(s(c, "anonce")), [nonceLen]byte(s(c, "snonce")), int(c["tk_len"].(float64)))
		check("ptk", fmt.Sprint(i), append(append(append([]byte{}, p.kck...), p.kek...), p.tk...), s(c, "want"))
	}
	for i, c := range cases["cmac"] {
		got := aesCMAC(s(c, "key"), s(c, "msg"))
		check("cmac", fmt.Sprint(i), got[:], s(c, "want"))
	}
	for i, c := range cases["unwrap"] {
		got, err := aesKeyUnwrap(s(c, "kek"), s(c, "wrapped"))
		if err != nil {
			got = []byte("error: " + err.Error())
		}
		check("unwrap", fmt.Sprint(i), got, s(c, "want"))
		// A wrapped key with one bit flipped must be refused.
		_, err = aesKeyUnwrap(s(c, "kek"), s(c, "tampered"))
		check("unwrap_tampered_rejected", fmt.Sprint(i), []byte(fmt.Sprint(err != nil)), []byte("true"))
	}

	names := make([]string, 0, len(tally))
	for k := range tally {
		names = append(names, k)
	}
	sort.Strings(names)
	total, match := 0, 0
	for _, k := range names {
		tl := tally[k]
		total += tl.Total
		match += tl.Match
		t.Logf("%-26s %4d / %4d match", k, tl.Match, tl.Total)
		for _, m := range tl.Mismatch[:min(3, len(tl.Mismatch))] {
			t.Logf("    %s", m)
		}
	}
	t.Logf("supplicant: %d / %d match", match, total)
	extWrite(t, "supplicant.json", tally)
	// Sanity: the harness must have seen the whole workload.
	if want := len(vectors) + 200 + 500 + 500 + 500 + 200 + 2*200; total != want {
		t.Fatalf("SANITY: checked %d values, want %d: wrong cases.json?", total, want)
	}
}

// TestExtPMKTime times one PMK derivation (PBKDF2-SHA1, 4096 rounds)
// the way the supplicant does it, like ref.py pmktime does for OpenSSL.
func TestVecCheckPMKTime(t *testing.T) {
	const n = 20
	if _, err := pmkFromPassphrase("ThisIsAPassword", "ThisIsASSID"); err != nil { // warm-up
		t.Fatal(err)
	}
	ms := make([]float64, n)
	for i := range ms {
		start := time.Now()
		if _, err := pmkFromPassphrase("ThisIsAPassword", "ThisIsASSID"); err != nil {
			t.Fatal(err)
		}
		ms[i] = float64(time.Since(start).Nanoseconds()) / 1e6
	}
	runs := append([]float64(nil), ms...)
	sort.Float64s(ms)
	med := (ms[n/2] + ms[(n-1)/2]) / 2
	t.Logf("vibe-supplicant PMK: median %.3f ms  min %.3f  max %.3f  (n=%d)", med, ms[0], ms[n-1], n)
	extWrite(t, "pmktime-go.json", map[string]any{"impl": "vibe-supplicant", "runs_ms": runs, "median_ms": med, "min_ms": ms[0], "max_ms": ms[n-1]})
}
