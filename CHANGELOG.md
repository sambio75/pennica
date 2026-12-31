# Changelog

## 0.1.0 - 2026-12-31

First version.

- Starts one OpenAI-compatible engine at the first request and stops it when idle
- Optional hours in which the model stays loaded
- Health checks, metrics and the model list never wake the GPU
- Answers cut by the engine reach the client as errors
- Install steps checked on a clean Debian 13 (Python 3.13) with llama.cpp b13863
