package discovery

import (
	"context"
	"encoding/json"
	"slices"
)

// Kimi 2.8.1 exposes model IDs and the efforts each accepts without starting a session.
// Decode only those fields. The provider configuration never travels to the server.
func kimiCatalog(ctx context.Context, found Found, opts Options) []Choice {
	ctx, cancel := context.WithTimeout(ctx, opts.Timeout)
	defer cancel()
	raw, err := opts.Answer(ctx, found.Path, "provider", "list", "--json")
	var catalog struct {
		Models map[string]struct {
			Label   string   `json:"displayName"`
			Efforts []string `json:"supportEfforts"`
		} `json:"models"`
	}
	if err != nil || json.Unmarshal(raw, &catalog) != nil || len(catalog.Models) == 0 {
		return nil
	}
	models := Choice{Key: ChoiceModel, Source: SourceToolDeclared, Labels: map[string]string{}, Narrows: map[string]map[string][]string{}}
	levels := Choice{Key: ChoiceThinkingLevel, Source: SourceToolDeclared}
	for id := range catalog.Models {
		if id == "" {
			return nil
		}
		models.Values = append(models.Values, id)
	}
	slices.Sort(models.Values)
	for _, id := range models.Values {
		row := catalog.Models[id]
		if row.Label != "" {
			models.Labels[id] = row.Label
		}
		models.Narrows[id] = map[string][]string{ChoiceThinkingLevel: append([]string{}, row.Efforts...)}
		for _, level := range row.Efforts {
			if level != "" && !slices.Contains(levels.Values, level) {
				levels.Values = append(levels.Values, level)
			}
		}
	}
	if len(levels.Values) == 0 {
		models.Narrows = nil
		return []Choice{models}
	}
	return []Choice{models, levels}
}
