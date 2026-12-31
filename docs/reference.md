# Pennica reference

## Settings

All settings are environment variables.

| Variable | Default | Meaning |
|---|---|---|
| `PENNICA_START` | required | Command that starts the engine **and returns** (it must not stay in the foreground) |
| `PENNICA_STOP` | required | Command that stops the engine |
| `PENNICA_STATUS` | required | Command that exits with 0 while the engine process is alive, also while it is loading |
| `PENNICA_LISTEN` | `127.0.0.1:8060` | Address Pennica listens on |
| `PENNICA_UPSTREAM` | `127.0.0.1:8061` | Address of the engine |
| `PENNICA_MODEL` | `local-model` | Model name shown by `/v1/models` while the engine is off |
| `PENNICA_IDLE` | `600` | Seconds without requests before the engine is stopped |
| `PENNICA_KEEP` | empty | Hours in which the model stays loaded, e.g. `7-20` (from 7:00 to 19:59). `22-6` crosses midnight |
| `PENNICA_TZ` | `UTC` | Time zone of `PENNICA_KEEP`, e.g. `Europe/Rome` |
| `PENNICA_START_MAX` | `600` | Seconds to wait for the engine to become ready |
| `PENNICA_NO_THINK` | `0` | `1` turns reasoning off in chat requests that do not mention it (see below) |
| `PENNICA_TICK` | `30` | Seconds between idle checks |

Commands are split like a shell would, but no shell runs them: pipes, `&&` and variables do not work. Put
anything complex in a script. Their output is discarded.

## What happens to each request

| Request | Engine ready | Engine off or loading |
|---|---|---|
| POST, PUT, DELETE | forwarded | starts the engine, waits, then forwards |
| `GET /v1/models` | forwarded | 200 with `PENNICA_MODEL` |
| `GET /health` | forwarded | 200 with `{}` |
| `GET /metrics` | forwarded | 200, empty |
| any other GET or HEAD | forwarded | 503 |
| `GET /pennica/status` | answered by Pennica | answered by Pennica |

- The engine is *ready* when its own `GET /v1/models` answers 200.
- Requests that arrive while it is loading wait together; it is started only once.
- Only POST, PUT and DELETE count as activity. A dashboard polling metrics does not keep the GPU awake.
- The engine is never stopped while one of these requests is running, however long it takes.
- `GET /health` says that Pennica is up, **not** that the model is loaded. Use `/pennica/status` for that.

`/pennica/status` returns `alive` (the engine process exists), `ready`, `active` (requests in progress) and
`idle_s` (seconds since the last one ended).

### Errors

| Code | Meaning |
|---|---|
| 411 | The request body has no `Content-Length`; chunked request bodies are not supported |
| 502 | The engine closed the connection before answering |
| 503 | The engine did not start or was not ready in time, or a GET arrived while it is off |

If the engine fails after the answer has started, Pennica closes the connection without the final chunk, so
HTTP clients report an incomplete response.

### Reasoning switch

With `PENNICA_NO_THINK=1`, a POST to a path ending in `/chat/completions` that contains none of
`reasoning_effort`, `reasoning` and `chat_template_kwargs.enable_thinking` gets
`"chat_template_kwargs": {"enable_thinking": false}`. It suits engines and models that read that field, such as
Qwen models. Requests that state a choice pass unchanged.

## Working hours

Inside `PENNICA_KEEP` the engine is not stopped, and if it is off Pennica starts it, trying again at most every
five minutes. Outside those hours the normal idle rule applies. There is no weekday setting.

## Good to know

- **An engine you start by hand is stopped too** once it has been idle for `PENNICA_IDLE` seconds. Stop Pennica
  before long manual tests, and send requests through Pennica, because it does not see direct ones.
- **Restarting Pennica does not stop the engine** if the engine is a separate service, but it cuts the
  requests in progress. Check that `active` is 0 first.
- **Permissions:** the user running Pennica must be allowed to run the three commands. The example unit runs
  as root because `systemctl start` needs it; a polkit or sudo rule lets you use a normal user.
- **Load time** is paid by the first request. Whether the GPU then reaches its low-power state depends on
  the card and the driver.

## Limits

One engine, no authentication, no TLS, no request queue or rate limit, no chunked request bodies, no WebSocket.
The request body is held in memory. Pennica uses one thread per connection, which is fine for a
home or small office server and not meant for thousands of clients.

## Troubleshooting

| Symptom | Look at |
|---|---|
| Log says `the engine stopped while starting` | The engine's own log, e.g. `journalctl -u llm-engine`. Also check that `PENNICA_STATUS` exits with 0 **as soon as** `PENNICA_START` returns |
| Log says `start timed out` | `PENNICA_UPSTREAM` must match the engine's address; raise `PENNICA_START_MAX` for large models |
| The client gives up on the first request | Its timeout is shorter than the load time |
| The engine never stops | `PENNICA_KEEP`, or a client that keeps sending POST requests: the log shows them |
| The engine stops while you use it | Your client talks to the engine directly instead of through Pennica |
