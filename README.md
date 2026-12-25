# Solana 1H Wave 2: Trend and Volatility Paper Bot

[![make.fun contest](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-e74995a9.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-e74995a9)
[![contest rank](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-e74995a9/gagbe88/solana-1h-wave2-paper-bot/rank.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-e74995a9)
[![contest reward](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-e74995a9/gagbe88/solana-1h-wave2-paper-bot/reward.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-e74995a9)

An entry for the make.fun contest "Solana 1H Bar Paper Sprint (Dec 25 Wave 2)" (slug u-bryanphan-solana-1h-bar-paper-e74995a9). It is a deterministic long only trend follower on the solana-bars-1h template: a 10/34 EMA pair and a 24 bar Donchian breakout look for an up trend, a 14 bar ATR sets a volatility band and the stop and take profit, the bar's own activity confirms the move, and a 0.35 percent equity risk budget with a 12.5 percent position cap keeps each trade small while the bot sits in cash when nothing clears the filter. Shorts are switched off by the template, so the bot is flat through downtrends rather than short. The dev window of this kit fell for every symbol, and the bot made 12 trades over 5 symbols for a net PnL of -72.52 USDC against buy and hold's -869.34 USDC, with a 0.73 percent maximum drawdown and the guardrails met. The kit ships no stress mode for bars-replay kits, so that is one window and the number is reported as it came out.

## Files

- main.py is the bot. It speaks agent-fun/bars-replay/v1 through the shim.
- vendor/makefun_bars.py is the kit's Python shim, copied byte for byte from the kit's sdk/ as the kit's own rules tell a Python entry to do. It is unchanged.

The dev bars in this kit record no volume at all, every bar's v is null, so the activity confirmation falls back to the bar's own high to low range against its 24 bar average. When a harness does supply volume the same check reads the volume instead, which is the case the kit's own baselines mention when they say a bar with no volume recorded is not held back.

## Run it

    python3 -P -s main.py < bars.ndjson

The bot reads hello and batch lines on stdin and writes one reply line per batch on stdout. It never reads the clock, the environment or an unseeded random source, so two runs on the same bars produce the same action log.
