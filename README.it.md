# Pennica

*[English](README.md)*

**Fai fare un pisolino alla tua GPU.** Pennica sta davanti a un server LLM locale: lo avvia alla prima
richiesta e lo ferma quando nessuno lo usa da un po'.

- Un solo file Python, solo libreria standard, nessun container.
- Funziona con qualsiasi server compatibile con le API OpenAI che si possa avviare e fermare con un comando.
- Controlli di salute, metriche ed elenco dei modelli non svegliano mai la GPU.
- Può tenere il modello caricato in orario di lavoro, così la prima richiesta del mattino non aspetta.
- Se il motore si ferma a metà risposta, il client riceve un errore, non un testo corto che sembra completo.

```
client ──> Pennica :8060 ──> motore :8061   (avviato su richiesta, fermato quando è inattivo)
```

## Per iniziare

Servono Python 3.9 o successivo e un motore che si avvii e si fermi con un comando. Con systemd:

1. Copia il programma e i due servizi di esempio:

   ```sh
   sudo install -D pennica.py /opt/pennica/pennica.py
   sudo cp examples/llm-engine.service examples/pennica.service /etc/systemd/system/
   ```

2. In `llm-engine.service` metti in `ExecStart` il comando del tuo motore, in ascolto su `127.0.0.1:8061`.
   In `pennica.service` imposta `PENNICA_MODEL` con il nome del modello servito.

3. Avvia Pennica, non il motore:

   ```sh
   sudo systemctl daemon-reload
   sudo systemctl enable --now pennica
   ```

4. Manda una richiesta. La prima aspetta il caricamento del modello:

   ```sh
   curl http://127.0.0.1:8060/v1/chat/completions -H 'Content-Type: application/json' \
     -d '{"model": "my-model", "messages": [{"role": "user", "content": "Ciao"}]}'
   ```

5. Guarda cosa succede:

   ```sh
   curl http://127.0.0.1:8060/pennica/status
   journalctl -u pennica -f
   ```

Nei client imposta un'attesa massima più lunga del tempo di caricamento del modello.

## Prima di aprirlo alla rete

Pennica **non ha autenticazione né TLS**, e qualsiasi POST può svegliare la GPU. Ascolta su 127.0.0.1, a meno
che tu non lo cambi. Per servire altre macchine mettici davanti un reverse proxy con le chiavi.

## È lo strumento giusto?

Pennica gestisce **un solo** motore. Per passare da un modello all'altro guarda
[llama-swap](https://github.com/mostlygeek/llama-swap), che fa molto di più. Pennica serve nel caso più
semplice: un modello, una GPU, un motore che gira già come servizio e il minor numero possibile di pezzi.

## Altro

- [Documentazione completa](docs/reference.md) (in inglese): impostazioni, comportamento, limiti, problemi comuni
- Test, senza GPU: `python3 -m unittest discover tests`

Licenza Apache 2.0, vedi [LICENSE](LICENSE) e [NOTICE](NOTICE).
