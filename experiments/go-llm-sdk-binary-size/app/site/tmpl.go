//go:build tmpl

// Package site, -tags tmpl build: the same page through html/template.
// html/template evaluates {{.Name}} with reflect (Value.MethodByName with a
// name known only at run time), which is what the article blames.
package site

import (
	"html/template"
	"strings"
)

var page = template.Must(template.New("p").Parse("<p>{{.Name}}: {{.Reply}}</p>"))

type data struct{ Name, Reply string }

func Render(name, reply string) string {
	var b strings.Builder
	if err := page.Execute(&b, data{name, reply}); err != nil {
		panic(err)
	}
	return b.String()
}

// page data that also carries the API client, the way a web app keeps its
// clients in the struct it hands to the template. The template never prints
// it; the client only becomes visible to reflect.
type withClient struct {
	Name, Reply string
	Client      any
}

func RenderWithClient(name, reply string, client any) string {
	var b strings.Builder
	if err := page.Execute(&b, withClient{name, reply, client}); err != nil {
		panic(err)
	}
	return b.String()
}
