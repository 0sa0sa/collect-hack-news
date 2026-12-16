// After: the same two requests with net/http and encoding/json only.
package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"net/http"

	"app/call"
)

func post(path string, headers map[string]string, body, out any) {
	b, err := json.Marshal(body)
	if err != nil {
		panic(err)
	}
	req, err := http.NewRequest("POST", call.BaseURL()+path, bytes.NewReader(b))
	if err != nil {
		panic(err)
	}
	req.Header.Set("content-type", "application/json")
	for k, v := range headers {
		req.Header.Set(k, v)
	}
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		panic(err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != 200 {
		panic(fmt.Sprintf("%s: HTTP %d", path, resp.StatusCode))
	}
	if err := json.NewDecoder(resp.Body).Decode(out); err != nil {
		panic(err)
	}
}

type textBlock struct {
	Text string `json:"text"`
	Type string `json:"type"`
}

type anthropicMessage struct {
	Content []textBlock `json:"content"`
	Role    string      `json:"role"`
}

type openaiMessage struct {
	Content string `json:"content"`
	Role    string `json:"role"`
}

func main() {
	var msg struct {
		Content []textBlock `json:"content"`
	}
	post("/v1/messages",
		map[string]string{"x-api-key": call.Key, "anthropic-version": "2023-06-01"},
		map[string]any{
			"model":      call.Model,
			"max_tokens": call.MaxTokens,
			"messages":   []anthropicMessage{{Role: "user", Content: []textBlock{{Type: "text", Text: call.Prompt}}}},
		}, &msg)
	fmt.Println(show("anthropic", msg.Content[0].Text, http.DefaultClient))

	var resp struct {
		Choices []struct {
			Message openaiMessage `json:"message"`
		} `json:"choices"`
	}
	post("/v1/chat/completions",
		map[string]string{"authorization": "Bearer " + call.Key},
		map[string]any{
			"model":    call.Model,
			"messages": []openaiMessage{{Role: "user", Content: call.Prompt}},
		}, &resp)
	fmt.Println(show("openai", resp.Choices[0].Message.Content, http.DefaultClient))
}
