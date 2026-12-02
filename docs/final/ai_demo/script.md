# AI Development Final: Video Script (Prachi Aswani)

Target: about 5:00 (~700 words at a normal pace, plus a ~20-second live demo). Record with the slides full screen and your webcam in the bottom-right corner; every slide leaves that corner empty.

Before recording, check that the plan/quota line on Slide 1 matches what you actually used, and practice the demo on Slide 3.

## Slide 1: How I used AI (~1:05)

Hi, I'm Prachi Aswani from the CallInsights team. We built a tool that learns from mortgage call-center calls for SPS, so their AI voice agent, Alex, knows what actually gets calls resolved.

For my part of the project, I'd say about half of my development work had real help from AI. I used two tools. From September to October, I used OpenAI's Codex CLI in the terminal. In November I switched to Claude Code with Claude Opus, inside VS Code. I used Codex on a ChatGPT Plus plan, and I hit the usage cap a few times during the big build phases. Claude I used through my SPS internship license, mostly in about four long agent sessions instead of lots of short chats.

Mostly I used agent mode, where the AI edits several files, runs the tests, and runs scripts. I also used chat for debugging, and instruction files like AGENTS.md and a plan document so it knew the rules.

My process stayed pretty simple: I write the plan, the AI builds one phase, the tests run, I review the diff, and then I fix things and commit. What changed was the size of the tasks. At Alpha I handed over whole phases. By Final I was giving it smaller tasks and checking every result against real data.

## Slide 2: Fake call data + first pipeline (~1:00)

My first example is from the start of the project. We couldn't use real customer data yet, so I had Codex generate 100 fake mortgage calls with no real personal info. Then it built the first pipeline: masking PII, splitting the calls into turns, and finding issues, behaviors, sentiment, and outcomes.

That's about 3,400 lines, and around 75% of it was written by AI. It saved us weeks, and the code was clean and passed its tests.

But there was a big problem. When we tested Codex on labeling the calls, it scored 100% on 28 test calls. That sounds great, but it was really a red flag. The AI wrote the data, so of course the AI could read it. The hand-made topic list also didn't fit real calls well, so we replaced it later with topics found in the real data. After the AI's part, I reviewed the diffs, fixed bugs, added tests, and re-checked everything once we had real data.

## Slide 3: Real-data study + Alex Turn Coach (~1:20 including demo)

My second example is my biggest one: the real-data study and the Alex Turn Coach. For this I used Claude Code inside VS Code. Let me quickly show it.

[DEMO, about 20 seconds. Switch to VS Code, open the Claude Code panel, and type something like: "Run the coach tests and explain what coach.py does." Show it running pytest and the green result, then switch back.]

We connected to about 846,000 real SPS call records. Claude explored the database with read-only summary queries, then wrote the discovery modules, the coach, the React page, and the tests. That was about 2,400 lines in one commit, plus about 900 more still in progress, and around 80% of it was written by AI. It also caught data quirks fast, like the agent ID being empty on every row.

The problems were mostly about judgment. Our first "resolved" label was too noisy, because 35% of loans call back within a week, so I limited it to repeat calls about the same issue. The AI was also quick to say "X causes Y," so I made it find patterns on January and February data and re-check them on March. I reviewed every stats decision and set privacy rules, like never printing transcripts.

## Slide 4: An attempt that failed (~0:50)

Not everything worked. I wanted an LLM to label whether each call was resolved. Claude set up a small 1.5-billion-parameter model on my laptop's CPU. It took about 40 seconds per call, which is almost five days for 10,000 calls. Worse, it labeled almost every call as resolved, so the labels were useless.

So I dropped it and kept the simple rule-based labels as the default. I added an "apply LLM" switch, so LLM labels only get used after I check that they agree with the rules, and we moved labeling to the company's GPU server. The AI also didn't know our company rules at first, like only installing packages from our internal registry, so I saved notes so it remembers.

The lesson: AI will build something that runs. It's on me to check that the output actually makes sense.

## Slide 5: Final reflection (~0:55)

Overall, AI was really effective. I think I got about twice as much done as I could alone. It helped most with boilerplate, like API routes, React pages, and tests, and with exploring a new database. It helped least with judgment calls, like what counts as "resolved" or what's actually causal, and with company setup. Those parts created extra work.

I'm confident in the parts that have tests and were checked on real data. I'm less sure about the stats until an expert reviews them.

From Alpha to Final, I went from "build the whole phase" to small tasks, tests first, and checks on real data. If I started over, I'd get real data sooner, write the instruction file on day one, and keep an AI log as I go. Going forward, I'll use AI like a fast teammate, but the design and the final call stay with me. Thanks!
