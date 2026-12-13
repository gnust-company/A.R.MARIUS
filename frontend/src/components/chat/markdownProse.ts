// How rendered Markdown looks wherever an agent's words are shown: chat bubbles, and an automation
// run's result (spec 006). Arbitrary Tailwind variants, no typography plugin.
export const MARKDOWN_PROSE = [
  '[&_p]:my-1 [&_p:first-child]:mt-0 [&_p:last-child]:mb-0',
  '[&_ul]:my-1 [&_ul]:list-disc [&_ul]:pl-5 [&_ol]:my-1 [&_ol]:list-decimal [&_ol]:pl-5 [&_li]:my-0.5',
  '[&_code]:font-mono [&_code]:text-[0.85em] [&_code]:bg-canvas-deep [&_code]:px-1 [&_code]:py-0.5 [&_code]:rounded',
  '[&_pre]:my-1 [&_pre]:bg-canvas-deep [&_pre]:border [&_pre]:border-line [&_pre]:rounded-md [&_pre]:p-2 [&_pre]:overflow-x-auto [&_pre_code]:bg-transparent [&_pre_code]:p-0',
  '[&_a]:text-sapphire-strong [&_a]:underline [&_h1]:font-display [&_h1]:text-body-md [&_h1]:my-1',
  '[&_h2]:font-display [&_h2]:text-body-sm [&_h3]:font-display [&_h3]:text-body-sm [&_h4]:font-display [&_h4]:text-body-sm',
  '[&_blockquote]:my-1 [&_blockquote]:border-l-2 [&_blockquote]:border-line-strong [&_blockquote]:pl-2 [&_blockquote]:text-ink-light',
  '[&_strong]:font-semibold [&_em]:italic [&_hr]:my-2 [&_hr]:border-line',
  '[&_table]:w-full [&_table]:border-collapse [&_table]:text-[13px] [&_table]:leading-[1.5]',
  '[&_th]:bg-canvas-deep [&_th]:px-2.5 [&_th]:py-1.5 [&_th]:text-left [&_th]:font-semibold [&_th]:align-bottom',
  '[&_td]:px-2.5 [&_td]:py-1.5 [&_td]:align-top [&_td]:border-t [&_td]:border-line',
  '[&_th+th]:border-l [&_th+th]:border-line [&_td+td]:border-l',
  '[&_del]:text-ink-muted [&_input[type=checkbox]]:mr-1.5 [&_input[type=checkbox]]:align-middle',
].join(' ');
