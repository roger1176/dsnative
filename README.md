# DSNative

**Wireless connection. Native experience.**

DSNative é uma ponte independente para apresentar um DualSense Bluetooth ao Windows 11 e aos jogos como um dispositivo USB virtual. A primeira entrega é um protótipo de bancada em linha de comando com um DualSense USB composto. Os objetivos do produto e os critérios para medir paridade estão no [roadmap](ROADMAP.md) e na [arquitetura](ARCHITECTURE.md). Alan Wake 2 é um dos títulos principais no [roteiro de validação](VALIDATION.md).

## Mockup da interface

![Conceito da tela Visão geral do DSNative em tema escuro, com um DualSense conectado via Bluetooth, bateria em 78% e USB virtual ativo](docs/images/dsnative-mockup.png)

Conceito visual da interface planejada para Windows 11. Os indicadores são ilustrativos.

## Estado

| Funcionalidade | Evidência |
| --- | --- |
| Tradução de entrada e saída HID, emulação USB/IP e cancelamento | Implementação com testes de protocolo e integração em loopback. |
| Toque, IMU, gatilhos, iluminação, vibração e bateria | Campos preservados ou traduzidos em testes com relatórios sintéticos. Validação em controle e jogo pendente. |
| USB composto e háptica HD | HID, reprodução e captura sob a mesma configuração USB. Háptica dos canais 3/4 via Bluetooth 0x32 validada com PCM sintético. Enumeração e atuação física pendentes em Windows. |
| Detecção, USB direto e reconexão | Implementados para um DualSense padrão. USB direto disponível para observação. Verificação no Windows pendente. |
| Áudio do alto-falante, fone e microfone físico | Planejados. A captura virtual devolve silêncio. |
| Múltiplos controles, UI e instalador | Planejados. |
| Prevenção de duplicidade | HidHide opcional via configuração manual na bancada. |

O código portátil pode ser verificado no macOS, Linux ou Windows via `python -m unittest discover -s tests -v`. O teste do fluxo USB/IP usa TCP em loopback e pode precisar de autorização em sandboxes que restringem sockets.

A licença do código do DSNative será definida antes de uma distribuição pública. Os descritores HID e USB Audio trazem seu [aviso de terceiros](THIRD-PARTY-NOTICES.md).

## Bancada Windows 11 x64

Use Python 3.13 x64, emparelhe um DualSense padrão no Windows e instale a [release oficial assinada do usbip-win2](https://github.com/vadimgrn/usbip-win2/releases/tag/v.0.9.8.1). Confirme a origem e a assinatura do pacote pelo Windows antes de executar o instalador. A instalação oficial do driver é uma etapa administrativa separada da ponte.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: --require-hashes -r requirements.txt
.\.venv\Scripts\python.exe -m dsnative list
.\.venv\Scripts\python.exe -m dsnative bridge --trace-audio
```

Aguarde a mensagem de conexão física. Com dois controles Bluetooth, use `bridge --index N` com o índice apresentado por `list` e confirme a escolha antes de usar o controle. Para observar a linha de base com cabo, desanexe o dispositivo virtual e use `probe-usb` ou `probe-usb --index N`.

Em um segundo terminal, use o binário oficial do usbip-win2. Se o diretório do executável estiver fora do PATH, chame-o pelo caminho completo.

```powershell
usbip.exe list -r 127.0.0.1
usbip.exe attach -r 127.0.0.1 -b 1-1 --once
usbip.exe port
```

Use um terminal elevado para o attach se a instalação exigir. A porta retornada identifica o dispositivo importado. Execute `.\scripts\Inspect-DualSenseAudio.ps1` para verificar a raiz composta, as funções HID e Media e os endpoints em um mesmo ContainerId. Mantenha sua saída de áudio usual como padrão. Siga o [roteiro de Alan Wake 2](VALIDATION.md) para medir háptica nativa e rumble separadamente.

Se o jogo enumerar dois controles, [HidHide](https://github.com/nefarius/HidHide/releases/tag/v1.5.230.0) permite ocultar apenas a instância física Bluetooth. Use o configurador oficial para autorizar o caminho do interpretador Python que executa a ponte e selecione a instância física após identificar o controle USB virtual. Registre suas mudanças para revertê-las depois do ensaio.

Ao encerrar, desanexe apenas a porta retornada para o DSNative com `usbip.exe detach -p N` e pare a ponte com Ctrl+C. A ponte escuta em 127.0.0.1 e funciona offline após a instalação das dependências.
