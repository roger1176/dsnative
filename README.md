# DSNative

**Wireless connection. Native experience.**

DSNative apresenta um DualSense Bluetooth ao Windows 11 e aos jogos como um dispositivo USB virtual composto, com HID e USB Audio. O projeto tem uma ponte de bancada e uma janela de desenvolvimento para conectar o controle. Alan Wake 2 é um dos títulos principais no [roteiro de validação](VALIDATION.md).

## Mockup da interface

![Conceito da tela Visão geral do DSNative em tema escuro, com um DualSense conectado via Bluetooth, bateria em 78% e USB virtual ativo](docs/images/dsnative-mockup.png)

Conceito visual da interface planejada para Windows 11. Os indicadores são ilustrativos.

A prévia navegável funciona offline no macOS, no Windows e no Linux. Abra-a com `python -m dsnative preview` ou abra `dsnative/preview/index.html` no navegador a partir do repositório clonado. A prévia permite simular os estados da conexão, navegar pelas telas, aplicar perfis e alternar o tema. Os controles da prévia operam apenas sobre dados simulados.

Em **Controles**, um modelo 3D texturizado do DualSense mostra o significado da barra de luz. Use **Ver verso** para girá-lo. Azul indica configuração, ciano identifica o controle, laranja acompanha testes, vermelho indica falha na emulação e verde confirma uma cor salva no perfil da sessão. A visualização respeita a preferência por movimento reduzido e usa uma imagem estática se o WebGL estiver indisponível. [Créditos do modelo e do renderizador](THIRD-PARTY-NOTICES.md)

Em **Controles → Adicionar controle**, a demonstração alterna entre dois DualSense simulados. Espere o LED branco aparecer no modelo 3D, use **Simular botão X** e salve um nome para o controle.

## Estado

| Funcionalidade | Evidência |
| --- | --- |
| Tradução HID e emulação USB/IP | Testes de protocolo e loopback. O Windows 11 enumerou o DualSense virtual e entregou um relatório HID a partir do controle Bluetooth. |
| Toque, IMU, gatilhos, iluminação, vibração e bateria | Campos preservados ou traduzidos em testes com relatórios sintéticos. Validação em controle e jogo pendente. |
| USB composto e háptica HD | HID, reprodução e captura enumerados no mesmo ContainerId no Windows 11. Háptica sentida no DualSense físico por Bluetooth em bancada e em Alan Wake 2 com HidHide. [Condições do ensaio](VALIDATION.md). |
| Detecção, USB direto e reconexão | Detecção e entrada verificadas em um DualSense padrão por USB e Bluetooth no Windows 11. Reconexão testada em simulação. |
| Áudio do alto-falante, fone e microfone físico | Planejados. A captura virtual devolve silêncio. |
| Interface gráfica | Janela no Windows 11 com conexão gerenciada, bateria, háptica e cadastro de controles. A prévia navegável apresenta o cadastro simulado e o modelo 3D. |
| Conexão gerenciada | A ponte empacotada conectou o DualSense e restaurou o filtro em uma sessão sem elevação no Predator. A homologação em outros PCs está pendente. |
| Múltiplos controles e instalador | O app cadastra um controle por vez e permite escolher um perfil salvo. A emulação simultânea ainda está planejada. Há um instalador por usuário para testes. |
| Prevenção de duplicidade | A conexão gerenciada usa HidHide para isolar o controle Bluetooth. A sessão restaura as alterações que fez no filtro. O modo de bancada também permite configuração manual. |

O código portátil pode ser verificado no macOS, Linux ou Windows via `python -m unittest discover -s tests -v`. O teste do fluxo USB/IP usa TCP em loopback e pode precisar de autorização em sandboxes que restringem sockets.

Com Node.js disponível, `node --test tests/test_preview.cjs` verifica navegação e interações simuladas.

O [GitHub Actions](https://github.com/roger1176/dsnative/actions/workflows/tests.yml) roda as suítes Python no Windows e no macOS, os testes da prévia HTML no Linux e uma verificação da janela empacotada no WebView2. Na branch principal, também testa a instalação integrada dos drivers em uma VM Windows.

A licença do código do DSNative será definida antes de uma distribuição pública. Os descritores HID e USB Audio trazem seu [aviso de terceiros](THIRD-PARTY-NOTICES.md).

## Pacote e instalador para Windows 11 x64

Em uma máquina de build Windows x64 com Python 3.13, execute `powershell -File scripts\Build-Windows.ps1`. O ZIP em `dist\windows\DSNative-Windows-x64.zip` inclui o Python e a janela. Extraia a pasta completa e abra **DSNative.exe**. A janela usa o Microsoft Edge WebView2 Runtime. Para usar a ponte, o PC precisa ter usbip-win2 e HidHide instalados conforme a seção de bancada. O pacote é uma compilação de teste sem assinatura.

Passe `-InnoCompiler CAMINHO\ISCC.exe` ao script para gerar também `DSNative-Setup-Windows-x64.exe`. O instalador de teste instala o app para o usuário atual e adiciona o atalho ao menu Iniciar. Quando falta algum driver, o setup baixa a versão oficial, confere o SHA-256 e pede a autorização do Windows para instalá-la. Se o Windows pedir para reiniciar, faça isso antes de usar o app. A remoção do app preserva os drivers compartilhados e os perfis locais. [Inno Setup](https://jrsoftware.org/inno-setup)

O assistente tem [interface própria do DSNative](scripts/installer/index.html). O Inno Setup roda em segundo plano para instalar os arquivos e preparar os drivers que faltarem.

Há também uma [prévia alternativa com carrossel e progresso simulado](scripts/installer-concept/index.html).

Na janela do DSNative, clique em **Adicionar controle**. O LED branco abaixo do touchpad pisca em um controle Bluetooth por vez. Aperte **X** no controle iluminado, dê um nome e clique em **Salvar perfil**. Use o perfil salvo para conectar o mesmo controle em sessões futuras. Os perfis são locais e identificam o controle pelo serial Bluetooth quando o Windows o fornece. Com o controle desligado, o app aguarda pelo perfil selecionado.

## Janela de desenvolvimento

No Windows 11 x64, com as dependências do build Windows, usbip-win2 e HidHide instalados, execute `py -3.13 -m dsnative app --worker-exe CAMINHO\DSNativeBench.exe`. O executável dedicado precisa ter um runtime Python isolado, acesso ao módulo DSNative e a dependência HID do projeto. O filtro limita o acesso ao executável dedicado.

Emparelhe um DualSense padrão por Bluetooth e clique em **Conectar**. Com dois ou mais DualSense Bluetooth conectados, aperte **X** no controle que deseja usar. O filtro e o dispositivo USB virtual se referem ao controle escolhido. Quando o USB virtual estiver ativo, abra o jogo e mantenha sua saída de áudio habitual no Windows. O contador mostra pacotes Bluetooth com efeitos hápticos nativos transmitidos pela ponte. Ao desconectar ou fechar a janela, o DSNative aguarda a remoção do USB virtual e a restauração do filtro.

A janela fixa de 1100 × 780 usa o layout da prévia HTML. A **Visão geral** mostra a atividade de háptica nativa. Em **Feedback háptico**, os comandos de vibração convencional aparecem em um gráfico separado. Os gráficos acompanham os últimos 60 segundos da sessão.

Ao abrir, o app consulta as releases do DSNative no GitHub em segundo plano. Se houver um instalador mais novo, a barra mostra o número da versão e o link **Ver versão e baixar**, que abre a página oficial no navegador. O download é manual e o app funciona offline.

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
