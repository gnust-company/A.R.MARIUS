package runtime

import (
	"context"
	"os"
	"strings"
	"testing"
	"time"

	"github.com/gnust-company/armarius-daemon/internal/agentcli"
)

// Opt in explicitly. This spends one real turn on the signed-in Kimi account.
// Use a model and effort pair advertised by the installed CLI.
func TestLiveKimiSelectedModelAndThinking(t *testing.T) {
	binary := os.Getenv("ARMARIUS_LIVE_KIMI_BINARY")
	model := os.Getenv("ARMARIUS_LIVE_KIMI_MODEL")
	level := os.Getenv("ARMARIUS_LIVE_KIMI_LEVEL")
	if binary == "" || model == "" || level == "" {
		t.Skip("set ARMARIUS_LIVE_KIMI_BINARY, ARMARIUS_LIVE_KIMI_MODEL and ARMARIUS_LIVE_KIMI_LEVEL for one real turn")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 90*time.Second)
	defer cancel()
	var reply strings.Builder
	out, err := (ACP{}).Run(ctx, Request{
		CLI: string(agentcli.Kimi), Binary: binary, WorkDir: t.TempDir(),
		Env:     []string{"HOME=" + os.Getenv("HOME"), "PATH=" + os.Getenv("PATH"), "LANG=C.UTF-8"},
		Message: "Reply with exactly OK. Do not use tools.",
		Options: map[string]string{"model": model, "thinking_level": level},
	}, func(e Event) {
		if e.Type == EventAssistantMessage {
			text, _ := e.Payload["text"].(string)
			reply.WriteString(text)
		}
	})
	if err != nil {
		t.Fatalf("Kimi turn failed (%s): %v", out.Failure, err)
	}
	if out.Session == "" || strings.TrimSpace(reply.String()) != "OK" {
		t.Fatal("expected a session and the exact reply OK")
	}
}
