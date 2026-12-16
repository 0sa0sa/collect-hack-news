// Before: both official SDKs in one program, one call each.
package main

import (
	"context"
	"fmt"

	"github.com/anthropics/anthropic-sdk-go"
	aoption "github.com/anthropics/anthropic-sdk-go/option"
	"github.com/openai/openai-go/v4"
	ooption "github.com/openai/openai-go/v4/option"

	"app/call"
)

func main() {
	ctx := context.Background()
	ac := anthropic.NewClient(
		aoption.WithoutEnvironmentDefaults(),
		aoption.WithAPIKey(call.Key),
		aoption.WithBaseURL(call.BaseURL()),
		aoption.WithMaxRetries(0),
	)
	msg, err := ac.Messages.New(ctx, anthropic.MessageNewParams{
		Model:     anthropic.Model(call.Model),
		MaxTokens: call.MaxTokens,
		Messages:  []anthropic.MessageParam{anthropic.NewUserMessage(anthropic.NewTextBlock(call.Prompt))},
	})
	if err != nil {
		panic(err)
	}
	fmt.Println(showA("anthropic", msg.Content[0].Text, &ac))

	oc := openai.NewClient(
		ooption.WithAPIKey(call.Key),
		ooption.WithBaseURL(call.BaseURL()+"/v1"),
		ooption.WithMaxRetries(0),
		ooption.WithUnsafeAllowHTTP(), // the mock is plain HTTP on 127.0.0.1
	)
	resp, err := oc.Chat.Completions.New(ctx, openai.ChatCompletionNewParams{
		Model:    call.Model,
		Messages: []openai.ChatCompletionMessageParamUnion{openai.UserMessage(call.Prompt)},
	})
	if err != nil {
		panic(err)
	}
	fmt.Println(showO("openai", resp.Choices[0].Message.Content, &oc))
}
