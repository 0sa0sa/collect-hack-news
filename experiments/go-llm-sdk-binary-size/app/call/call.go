// Package call holds what every client sends: one short request, the same
// for the SDK programs and the net/http program. BaseURL points at the
// local mock server (cmd/mock); nothing here talks to a real API.
package call

import "os"

const (
	Model     = "test-model"
	Prompt    = "hello"
	MaxTokens = 64
	Key       = "dummy-key-for-local-mock"
)

func BaseURL() string {
	if u := os.Getenv("MOCK_URL"); u != "" {
		return u
	}
	return "http://127.0.0.1:18080"
}
