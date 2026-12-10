# AI design assistant

The assistant is an optional way to write a [custom antenna specification](custom.md): you describe
what you need, it asks about what matters (band, gain, size, board, feed), says what is realistic,
and, when the design is agreed, writes the specification. Antenna Studio checks it before you see
it, saves it, and offers to tune it in HFSS.

It works with several AI providers. Choose one and give it an API key; nothing else changes.

```bash
pip install "antenna-studio[ai]"
antenna-studio assistant providers                        # the providers, and which have a key
antenna-studio assistant set-key --provider gemini        # once per provider
antenna-studio assistant --provider gemini                # or set a default (below)
```

## Providers

| Provider | `--provider` | Default model | API key |
|---|---|---|---|
| Anthropic (Claude) | `anthropic` | `claude-opus-5-5` | `ANTHROPIC_API_KEY`, `ant auth login`, or the keychain |
| OpenAI | `openai` | `gpt-6.2-astra` | `OPENAI_API_KEY` or the keychain |
| Google Gemini | `gemini` | `gemini-4-hydrogen` | `GEMINI_API_KEY` (or `GOOGLE_API_KEY`) or the keychain |
| Any OpenAI-compatible service | `openai-compatible` | name it with `--model` | `OPENAI_COMPATIBLE_API_KEY` or the keychain; none for local servers |

`--model` picks another of the provider's models (for example `--model gemini-4-carbon`, Google's
strongest reasoning model). `openai-compatible` covers services that offer the OpenAI Chat
Completions API, such as OpenRouter, Mistral, DeepSeek and Groq, and local servers such as Ollama
or LM Studio; give their address with `--base-url`:

```bash
antenna-studio assistant --provider openai-compatible --base-url http://localhost:11434/v1 --model qwen3
```

Set a default in `config.toml` in the user config folder (or with environment variables such as
`ANTENNA_STUDIO_ASSISTANT__PROVIDER=gemini`):

```toml
[assistant]
provider = "gemini"
model = "gemini-4-carbon"        # optional; the provider's default when left out
# base_url = "..."               # for openai-compatible
```

Models differ in how well they write consistent geometry. Whichever you use, every specification
goes through the same checker before it is saved (below).

## In the desktop app

The Assistant page has the same conversation: choose the provider and model, save a key, and talk
through the design. When a reply holds a specification that passes the check, the panel beside
the conversation shows it, and **Open in Custom** puts it in the Custom page, unsaved, to review,
save and tune.

## API keys

`antenna-studio assistant set-key --provider <name>` saves a key in the operating system's keychain
(Windows Credential Manager, macOS Keychain, Secret Service on Linux), never in a file;
`forget-key --provider <name>` removes it. A saved key is used first, then the provider's
environment variable. For Anthropic, a sign-in made with `ant auth login` also works.

## Privacy and cost

What you type in the assistant, and its replies, are sent to the provider you choose and billed to
your account with it (a local server keeps everything on your machine). Nothing is sent anywhere
unless you start the assistant. The rest of Antenna Studio works without it.

## What it checks

Every specification the assistant writes goes through the same checker as
`antenna-studio spec check`. If it finds problems (an undefined material, a tuned variable with
its start value outside its range, a port that a tuned variable would move, mixed units), they
are sent back to the model, which answers with a corrected specification, up to two times.
A specification that passes is saved to `<projects>/specs/` (or `--out`); one that still has
problems is not saved, and the problems are listed.

The check covers the specification's consistency, not its physics: the HFSS tune and the design
report are what show whether the antenna works.

## How each provider is called

- Anthropic: Anthropic's SDK, streamed, adaptive thinking at high effort, the fixed instructions
  cached, and server-side fallback if a request is declined.
- Google Gemini: Google's SDK (`google-genai`), streamed, at high thinking level. Every part of
  each reply, including Gemini's thought signatures, is sent back unchanged on the next turn, as
  Gemini requires.
- OpenAI and OpenAI-compatible services: the OpenAI SDK's Chat Completions API, streamed. OpenAI is
  asked for high reasoning effort.
