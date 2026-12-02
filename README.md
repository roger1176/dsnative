# DSNative

**Wireless connection. Native experience.**

DSNative apresenta um DualSense Bluetooth ao Windows 11 e aos jogos como um dispositivo USB virtual composto, com HID e USB Audio. O projeto tem uma ponte de bancada e uma janela de desenvolvimento para conectar o controle. Alan Wake 2 é um dos títulos principais no [roteiro de validação](VALIDATION.md).

## Mockup da interface

![Conceito da tela Visão geral do DSNative em tema escuro, com um DualSense conectado via Bluetooth, bateria em 78% e USB virtual ativo](docs/images/dsnative-mockup.png)

Conceito visual da interface planejada para Windows 11. Os indicadores são ilustrativos.

A prévia navegável funciona offline no macOS, no Windows e no Linux. Abra-a com `python -m dsnative preview` ou abra `dsnative/preview/index.html` no navegador a partir do repositório clonado. A prévia permite simular os estados da conexão, navegar pelas telas, aplicar perfis e alternar o tema. Os controles da prévia operam apenas sobre dados simulados.

Em **Controles**, um modelo 3D texturizado do DualSense mostra o significado da barra de luz. Use **Ver verso** para girá-lo. Azul indica configuração, ciano identifica o controle, laranja acompanha testes, vermelho indica falha na emulação e verde confirma uma cor salva no perfil da sessão. A visualização respeita a preferência por movimento reduzido e usa uma imagem estática se o WebGL estiver indisponível. [Créditos do modelo e do renderizador](THIRD-PARTY-NOTICES.md)

## Estado

| Funcionalidade | Evidência |
| --- | --- |
| Tradução HID e emulação USB/IP | Testes de protocolo e loopback. O Windows 11 enumerou o DualSense virtual e entregou um relatório HID a partir do controle Bluetooth. |
| Toque, IMU, gatilhos, iluminação, vibração e bateria | Campos preservados ou traduzidos em testes com relatórios sintéticos. Validação em controle e jogo pendente. |
| USB composto e háptica HD | HID, reprodução e captura enumerados no mesmo ContainerId no Windows 11. Háptica sentida no DualSense físico por Bluetooth em bancada e em Alan Wake 2 com HidHide. [Condições do ensaio](VALIDATION.md). |
| Detecção, USB direto e reconexão | Detecção e entrada verificadas em um DualSense padrão por USB e Bluetooth no Windows 11. Reconexão testada em simulação. |
| Áudio do alto-falante, fone e microfone físico | Planejados. A captura virtual devolve silêncio. |
| Interface gráfica | Janela de desenvolvimento no Windows 11 com conexão gerenciada, bateria e contagem de pacotes com efeitos hápticos. Perfis e visualização 3D estão disponíveis na prévia navegável. |
| Conexão gerenciada | A conexão automática e a restauração do filtro foram verificadas no Predator. O instalador e a validação do uso diário como usuário comum estão pendentes. |
| Múltiplos controles e instalador | Planejados. |
| Prevenção de duplicidade | A conexão gerenciada usa HidHide para isolar o controle Bluetooth. A sessão restaura as alterações que fez no filtro. O modo de bancada também permite configuração manual. |

O código portátil pode ser verificado no macOS, Linux ou Windows via `python -m unittest discover -s tests -v`. O teste do fluxo USB/IP usa TCP em loopback e pode precisar de autorização em sandboxes que restringem sockets.

Com Node.js disponível, `node --test tests/test_preview.cjs` verifica navegação e interações simuladas.

A licença do código do DSNative será definida antes de uma distribuição pública. Os descritores HID e USB Audio trazem seu [aviso de terceiros](THIRD-PARTY-NOTICES.md).

## Janela de desenvolvimento

No Windows 11 x64, com Python 3.13 com Tk, usbip-win2 e HidHide instalados, execute `py -3.13 -m dsnative app --worker-exe CAMINHO\DSNativeBench.exe`. O executável dedicado precisa ter um runtime Python isolado, acesso ao módulo DSNative e a dependência HID do projeto. O filtro limita o acesso ao executável dedicado.

Emparelhe um DualSense padrão por Bluetooth, clique em **Conectar** e siga a indicação na tela. Quando o USB virtual estiver ativo, abra o jogo e mantenha sua saída de áudio habitual no Windows. O contador mostra pacotes Bluetooth com efeitos hápticos nativos transmitidos pela ponte. Ao desconectar ou fechar a janela, o DSNative aguarda a remoção do USB virtual e a restauração do filtro.

## Bancada Windows 11 x64

Use Python 3.13 x64, emparelhe um DualSense padrão no Windows e instale a [release oficial assinada do usbip-win2](https://github.com/vadimgrn/usbip-win2/releases/tag/v.0.9.8.1). Confirme a origem e a assinatura do pacote pelo Windows antes de executar o instalador. A instalação oficial do driver é uma etapa administrativa separada da ponte.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: --require-hashes -r requirements.txt
.\.venv\Scripts\python.exe -m dsnative list
.\.venv\Scripts\python.exe -m dsnative bridge --trace-log dsnative-audio.log
```

Aguarde a mensagem de conexão física. Com dois controles Bluetooth, use `bridge --index N` com o índice apresentado por `list` e confirme a escolha antes de usar o controle. Para observar a linha de base com cabo, desanexe o dispositivo virtual e use `probe-usb` ou `probe-usb --index N`.

Em um segundo terminal, use o binário oficial do usbip-win2. Se o diretório do executável estiver fora do PATH, chame-o pelo caminho completo.

```powershell
usbip.exe list -r 127.0.0.1
usbip.exe attach -r 127.0.0.1 -b 1-1 --once
usbip.exe port
```

Use um terminal elevado para o attach se a instalação exigir. A porta retornada identifica o dispositivo importado. No terminal com o ambiente Python configurado, execute o diagnóstico após o attach e novamente depois de repetir a ação no jogo.

```powershell
.\.venv\Scripts\python.exe -m dsnative diagnose --trace-log dsnative-audio.log
```

O comando verifica o controle Bluetooth, o driver usbip-win2, a exportação USB/IP e a associação PnP de HID e áudio. Com `--trace-log`, também resume a última amostra da sessão de áudio mais recente. A ponte registra uma amostra a cada cinco segundos. Use `--port` se a ponte estiver em outra porta local. Mantenha sua saída de áudio usual como padrão e siga o [roteiro de Alan Wake 2](VALIDATION.md) para medir háptica nativa e rumble separadamente.

Se o jogo enumerar dois controles, [HidHide](https://github.com/nefarius/HidHide/releases/tag/v1.5.230.0) permite ocultar apenas a instância física Bluetooth. Use o configurador oficial para autorizar o caminho do interpretador Python que executa a ponte e selecione a instância física após identificar o controle USB virtual. Registre suas mudanças para revertê-las depois do ensaio.

Ao encerrar, desanexe apenas a porta retornada para o DSNative com `usbip.exe detach -p N` e pare a ponte com Ctrl+C. A ponte escuta em 127.0.0.1 e funciona offline após a instalação das dependências.
