// Before: one Chat Completions call with the official OpenAI Go SDK.
package main

import (
	"context"
	"fmt"

	"github.com/openai/openai-go/v4"
	"github.com/openai/openai-go/v4/option"

	"app/call"
)

func main() {
	client := openai.NewClient(
		option.WithAPIKey(call.Key),
		option.WithBaseURL(call.BaseURL()+"/v1"),
		option.WithMaxRetries(0),
		option.WithUnsafeAllowHTTP(), // the mock is plain HTTP on 127.0.0.1
	)
	resp, err := client.Chat.Completions.New(context.Background(), openai.ChatCompletionNewParams{
		Model:    call.Model,
		Messages: []openai.ChatCompletionMessageParamUnion{openai.UserMessage(call.Prompt)},
	})
	if err != nil {
		panic(err)
	}
	fmt.Println(show("openai", resp.Choices[0].Message.Content, &client))
}
