// Before: one Messages call with the official Anthropic Go SDK.
package main

import (
	"context"
	"fmt"

	"github.com/anthropics/anthropic-sdk-go"
	"github.com/anthropics/anthropic-sdk-go/option"

	"app/call"
)

func main() {
	client := anthropic.NewClient(
		option.WithoutEnvironmentDefaults(),
		option.WithAPIKey(call.Key),
		option.WithBaseURL(call.BaseURL()),
		option.WithMaxRetries(0),
	)
	msg, err := client.Messages.New(context.Background(), anthropic.MessageNewParams{
		Model:     anthropic.Model(call.Model),
		MaxTokens: call.MaxTokens,
		Messages:  []anthropic.MessageParam{anthropic.NewUserMessage(anthropic.NewTextBlock(call.Prompt))},
	})
	if err != nil {
		panic(err)
	}
	fmt.Println(show("anthropic", msg.Content[0].Text, &client))
}
