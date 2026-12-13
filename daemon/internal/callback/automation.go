package callback

import (
	"context"
	"encoding/json"
)

// automationCommands are what a Basic automation's run may do (spec 006, R6): hand back files.
//
// The run is found from its token on the server's side, so nothing here names a run, a task or a
// project; the shape mirrors `task publish` so an agent that knows one knows the other.
func automationCommands() []Command {
	return []Command{
		{
			Name:  "automation publish",
			Group: GroupAutomation,
			Summary: "Hand back a file as part of this automation run's result. Safe to repeat: the " +
				"same name with the same bytes is recorded once. At most 10 files of 25 MiB each.",
			Params: []Param{
				{Name: "name", Type: TypeString, Required: true, Description: "The file's name, e.g. report.md."},
				{Name: "content", Type: TypeString, Description: "The text of it, for a text file."},
				{Name: "content_b64", Type: TypeString, Description: "The bytes of it, base64, for anything not text."},
				{Name: "content_sha256", Type: TypeString, Description: "Checksum of the bytes, if you have one."},
			},
			Call: func(ctx context.Context, c *Client, args Args) (json.RawMessage, error) {
				return c.Call(ctx, "POST", "/agent/automation-run/files",
					body(args, "name", "content", "content_b64", "content_sha256"))
			},
		},
	}
}

// automationRun is the whole toolset of an automation's run: its own commands and the local ones
// about the disk. Not `whoami`, nor any task, project or interview command: each of those asks
// a door that needs an agent, and an automation's run has none (spec 006, R1).
func automationRun() []Command {
	var mine []Command
	for _, cmd := range All() {
		switch {
		case cmd.Group == GroupAutomation:
			mine = append(mine, cmd)
		case cmd.Group == GroupAny && cmd.Name != "whoami":
			mine = append(mine, cmd)
		}
	}
	return mine
}
