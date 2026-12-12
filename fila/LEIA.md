# Fila de posts (Modo Advocacia)

Regra do Matheus (12/12/2026): no máximo 5 posts agendados por rede no Buffer.
Os próximos ficam aqui em `fila.json` e entram no Buffer conforme os agendados vão saindo.

- `python3 fila/repor.py --teste` mostra o que faria.
- `python3 fila/repor.py` corta o excesso (guarda na fila) e repõe até 5 por rede.
- Lote novo aprovado: adicionar os posts em `fila.json` (canal, channelId, dueAt com -03:00, text, imagens, metadata) e rodar o script.

Só os posts desta central contam (ids em `nossos.json`). Posts feitos por outras pessoas ou conversas, em qualquer rede, são ignorados: não contam no limite e nunca são apagados.
