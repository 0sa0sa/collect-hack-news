// mock: a local stand-in for the two APIs, on 127.0.0.1 only. It answers
// /v1/messages and /v1/chat/completions with a fixed reply and appends each
// request (path + body with keys sorted) to -log, so the SDK programs and
// the net/http program can be checked for sending the same thing.
package main

import (
	"encoding/json"
	"flag"
	"io"
	"log"
	"net/http"
	"os"
	"sync"
)

const anthropicReply = `{"id":"msg_mock","type":"message","role":"assistant","model":"test-model",` +
	`"content":[{"type":"text","text":"pong from mock A"}],"stop_reason":"end_turn","stop_sequence":null,` +
	`"usage":{"input_tokens":1,"output_tokens":4}}`

const openaiReply = `{"id":"chatcmpl-mock","object":"chat.completion","created":0,"model":"test-model",` +
	`"choices":[{"index":0,"message":{"role":"assistant","content":"pong from mock O","refusal":null},` +
	`"logprobs":null,"finish_reason":"stop"}],"usage":{"prompt_tokens":1,"completion_tokens":4,"total_tokens":5}}`

func main() {
	addr := flag.String("addr", "127.0.0.1:18080", "listen address")
	logPath := flag.String("log", "", "append one JSON line per request")
	flag.Parse()
	var mu sync.Mutex
	var out io.Writer = io.Discard
	if *logPath != "" {
		f, err := os.OpenFile(*logPath, os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0o644)
		if err != nil {
			log.Fatal(err)
		}
		out = f
	}
	handle := func(reply string) http.HandlerFunc {
		return func(w http.ResponseWriter, r *http.Request) {
			var body any
			if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
				http.Error(w, err.Error(), 400)
				return
			}
			line, _ := json.Marshal(map[string]any{"path": r.URL.Path, "body": body}) // map keys come out sorted
			mu.Lock()
			out.Write(append(line, '\n'))
			mu.Unlock()
			w.Header().Set("content-type", "application/json")
			io.WriteString(w, reply)
		}
	}
	http.HandleFunc("POST /v1/messages", handle(anthropicReply))
	http.HandleFunc("POST /v1/chat/completions", handle(openaiReply))
	http.HandleFunc("GET /health", func(w http.ResponseWriter, r *http.Request) { io.WriteString(w, "ok") })
	log.Fatal(http.ListenAndServe(*addr, nil))
}
