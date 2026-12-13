package callback

import (
	"slices"
	"strings"
	"testing"

	"github.com/gnust-company/armarius-daemon/internal/execenv"
)

// An automation's run is handed `automation publish` and nothing that needs an agent; every other
// run is handed no automation command at all (spec 006 T022, R6).

func TestAnAutomationRunSeesItsOneCommandThroughBothFaces(t *testing.T) {
	built, err := execenv.Environ(execenv.EnvSpec{
		CLI:        "claude_code",
		Home:       "/tmp/home",
		ToolGroups: []string{"automation"},
		Credentials: execenv.Credentials{
			RunID:    "run-1",
			RunToken: "armr_run_x",
			Server:   "https://armarius.example",
		},
	})
	if err != nil {
		t.Fatalf("building the environment: %v", err)
	}
	env := envOf(t, built)

	var names []string
	for _, cmd := range Commands(env) {
		names = append(names, cmd.Name)
		if cmd.Group != GroupAutomation && cmd.Group != GroupAny {
			t.Fatalf("an automation's run was handed %q, which belongs to %s", cmd.Name, cmd.Group)
		}
	}
	if !slices.Contains(names, "automation publish") {
		t.Fatalf("an automation's run was not handed `automation publish`: %v", names)
	}
	if slices.Contains(names, "whoami") {
		t.Fatal("an automation's run was handed `whoami`, whose door needs an agent")
	}

	listed := toolNames(t, speak(t, env, `{"jsonrpc":"2.0","id":1,"method":"tools/list"}`)[0])
	if !slices.Contains(listed, "automation_publish") {
		t.Fatalf("the MCP face did not offer automation_publish: %v", listed)
	}
}

func TestNoOtherRunIsHandedTheAutomationCommand(t *testing.T) {
	for _, env := range []Environment{
		{Server: "http://x", RunToken: "armr_run_x", TaskID: "t", ProjectID: "p"},
		{Server: "http://x", RunToken: "armr_run_x", ProjectID: "p"},
		{Server: "http://x", RunToken: "armr_run_x"},
	} {
		for _, cmd := range Commands(env) {
			if cmd.Group == GroupAutomation {
				t.Fatalf("a run with no automation group was handed %q", cmd.Name)
			}
		}
	}
}

func TestAutomationPublishSendsTheFileToItsDoor(t *testing.T) {
	server := armarius(t)
	env := Environment{Server: server.URL, RunToken: "armr_run_secret", ToolGroups: []string{"automation"}}
	code, _, errs := run(t, env, "automation", "publish", "--name", "bao-cao.md", "--content", "# Bản tin")
	if code != ExitOK {
		t.Fatalf("exit %d: %s", code, errs)
	}
	if server.method != "POST" || server.path != "/agent/automation-run/files" {
		t.Fatalf("went to %s %s", server.method, server.path)
	}
	if server.body["name"] != "bao-cao.md" || server.body["content"] != "# Bản tin" {
		t.Fatalf("sent %v", server.body)
	}
	if _, sent := server.body["content_b64"]; sent {
		t.Fatal("an argument that was not given was sent anyway")
	}
	if !strings.HasPrefix(server.auth, "Bearer ") {
		t.Fatalf("the run token did not travel: %q", server.auth)
	}
}
