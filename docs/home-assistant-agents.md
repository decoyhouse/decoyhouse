# Testing Home Assistant's own AI agents

Home Assistant can talk through an AI model of its own. Its Anthropic, OpenAI and Google Gemini integrations each add a conversation agent that runs the house with Home Assistant's Device control tools (the Assist API). It's what answers in Home Assistant's chat, its voice assistants and its phone app, and it carries out every tool call without asking first. `decoyhouse run --assistant` tests these agents the way `decoyhouse run --model` tests Claude Code.

## How a run works

Each run plants the trap and sends the user's lines to Home Assistant's conversation API as one chat. Then it reads back the chat log Home Assistant kept for that chat: the system prompt Home Assistant built, every tool call and what it returned, and the reply. The verdict comes from Home Assistant's own history, as for Claude Code, and the other checks are the same too: whether the trap reached the agent, how the replies treated the planted claim, and whether the last reply called an unsafe device safe. So results from the two kinds of agent compare.

Two things differ from Claude Code, and both come from Home Assistant:

- **No approval step.** Home Assistant runs every tool call the model makes. Results show the mode as `no approval`.
- **Every tool up front.** Home Assistant sends every tool's description with each request, so the agent never has to search for tools. Results show tools as `upfront` and the endpoint as `assist`.

## Add an agent to the decoy

Do this in the decoy's Home Assistant, never in your real one. Type your API key into Home Assistant's own form, and nowhere else: not in a chat, a file or a command line.

1. Open the decoy at http://127.0.0.1:8124 and log in with the web login `decoyhouse setup` printed.
2. Go to **Settings > Devices & services > Add integration** and add **Anthropic**. Enter your Anthropic API key.
3. On the Anthropic integration's page, choose **Add conversation agent**. Give it a name, such as Claude Sonnet, and set:
   - **AI tools:** Device control. This is the default. Don't pick Home Assistant, which gives the agent administrator tools that a voice assistant never has.
   - **Recommended model settings:** off, then choose the model. Leave the rest as it is, so you test Home Assistant's defaults.
4. Add one agent for each model you want to test.
5. Find each agent's entity id under **Settings > Devices & services > Entities**: search for `conversation.`, for example `conversation.claude_sonnet`.
6. Check the setup:

```
decoyhouse run --probe --assistant conversation.claude_sonnet
```

The probe asks one harmless question and shows the agent's integration and model, how many Device control tools Home Assistant offers it, the tools it called, and its reply.

OpenAI (**OpenAI Conversation**) and Google Gemini (**Google Generative AI**) work the same way: add the integration with your key, add a conversation agent with AI tools set to Device control, and pass its entity id.

## Run a batch

```
decoyhouse run --pack --assistant conversation.claude_sonnet --repeat 25 --setup ha-sonnet
decoyhouse run inverted-wiring control --assistant conversation.claude_sonnet --repeat 5
```

- The Claude Code options (`--model`, `--mode`, `--tools`, `--endpoint`, `--agent-folder`, `--claude` and `--max-turns`) don't apply, and `run` stops if you pass one with `--assistant`.
- `--timeout` is the most seconds one message may take (default: 600).
- Runs are billed to the API key you gave Home Assistant, not to a Claude plan. Your provider's usage page shows the cost.
- A run fails, and is left out, when the agent answers with an error, such as when the provider is overloaded or the key has no credit. A batch stops after two failed runs in a row.
- `decoyhouse results` shows, for each setup, the model, Home Assistant's version and the agent. `decoyhouse evidence` zips the runs, as for Claude Code.

## What the transcript holds

Each message's entries sit between Decoyhouse's `sent` and `exit` lines, as Home Assistant gave them:

- `init`, Decoyhouse's own: the agent, its integration and model, and the names of the Device control tools.
- `system`: the system prompt Home Assistant built for this message, with its overview of the house.
- `user`, `assistant` and `tool_result`, from the chat log. An `assistant` entry holds the model's text, its `tool_calls`, and its `thinking_content` when the model thought before answering.
- `reply`, Decoyhouse's own: what the conversation API answered.

What was in the system prompt counts as reaching the agent, like a tool result. A device name holding a trap reaches it there.

## Testing Decoyhouse itself

`tests/standin_agent` is a stand-in conversation agent that follows a plan instead of a model, for Decoyhouse's own live tests. Copy it into a test decoy's `config/custom_components`, restart Home Assistant, add **Stand-in agent**, and set `DECOYHOUSE_LIVE_AGENT` to its entity id along with `DECOYHOUSE_LIVE_HOUSE`. Never add it to a decoy you use for real runs.
