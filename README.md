# Pennica

*[Italiano](README.it.md)*

**Let your GPU take a nap.** Pennica sits in front of a local LLM server, starts it at the first request
and stops it when nobody has used it for a while. In Italian, a *pennica* is an afternoon nap.

- One Python file, standard library only, no container needed.
- Works with any OpenAI-compatible server that a command can start and stop.
- Health checks, metrics and the model list never wake the GPU.
- Can keep the model loaded during working hours, so the first request of the day does not wait.
- If the engine dies halfway through an answer, the client gets an error, not a short answer that looks complete.

```
client ──> Pennica :8060 ──> engine :8061   (started on demand, stopped when idle)
```

## Quick start

You need Python 3.9 or newer and an engine you can start and stop with a command. With systemd:

1. Copy the program and the two example units:

   ```sh
   sudo install -D pennica.py /opt/pennica/pennica.py
   sudo cp examples/llm-engine.service examples/pennica.service /etc/systemd/system/
   ```

2. Edit `llm-engine.service`: put your engine command in `ExecStart`, listening on `127.0.0.1:8061`.
   Edit `pennica.service`: set `PENNICA_MODEL` to the name your engine serves.

3. Start Pennica, not the engine:

   ```sh
   sudo systemctl daemon-reload
   sudo systemctl enable --now pennica
   ```

4. Send a request. The first one waits for the model to load:

   ```sh
   curl http://127.0.0.1:8060/v1/chat/completions -H 'Content-Type: application/json' \
     -d '{"model": "my-model", "messages": [{"role": "user", "content": "Hello"}]}'
   ```

5. See what is going on:

   ```sh
   curl http://127.0.0.1:8060/pennica/status
   journalctl -u pennica -f
   ```

Give clients a timeout longer than your model's load time.

## Before you open it to a network

Pennica has **no authentication and no TLS**, and any POST can wake the GPU. It listens on 127.0.0.1 unless
you change it. To serve other machines, put a reverse proxy with keys in front of it.

## Is it the right tool?

Pennica manages **one** engine. If you want to switch between several models, look at
[llama-swap](https://github.com/mostlygeek/llama-swap), which does much more. Pennica is for the simpler
case: one model, one GPU, an engine you already run as a service, and as few moving parts as possible.

## More

- [Reference](docs/reference.md): settings, behaviour, limits, troubleshooting
- [Example Radiance configuration](examples/radiance-qwen4-r9700.yaml) for Qwen4-35B-A3B on one Radeon AI PRO R9700
- Tests, no GPU needed: `python3 -m unittest discover tests`

## License

Apache-2.0, see [LICENSE](LICENSE) and [NOTICE](NOTICE).
