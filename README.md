# DSNative

Use um DualSense padrão por Bluetooth em jogos de Windows 11 x64 que enviam efeitos ao controle por USB. O DSNative apresenta ao jogo um único dispositivo USB virtual com HID e USB Audio. Ele lê os canais de áudio háptico enviados pelo jogo e os encaminha aos atuadores do controle por Bluetooth. A vibração convencional e os gatilhos percorrem o caminho HID.

**[Baixar o instalador para Windows 11 x64](https://github.com/roger1176/dsnative/releases/download/v0.3.0/DSNative-Setup-Windows-x64.exe)** · [Arquivos e somas SHA-256 da v0.3.0](https://github.com/roger1176/dsnative/releases/tag/v0.3.0)

**Build de teste 0.3.1** · [Baixar o instalador](https://github.com/roger1176/dsnative/releases/download/v0.3.1-test.1/DSNative-Setup-Windows-x64.exe) · [Notas e somas SHA-256](https://github.com/roger1176/dsnative/releases/tag/v0.3.1-test.1)

A build de teste inclui a correção da instalação do HidHide em perfis novos do Windows, abas por controle e o fundo animado. A instalação limpa, a reinstalação, a desinstalação e as janelas WebView2 passaram na VM Windows. A mesma revisão passou nos testes Python em macOS Intel. O teste com um DualSense físico segue pendente. [Testes no Windows e da prévia](https://github.com/roger1176/dsnative/actions/runs/51684416638) · [Testes no macOS Intel](https://github.com/roger1176/dsnative/actions/runs/51686151758)

## Mudanças na v0.3.0

- **Adicionado** — painel de dispositivos Bluetooth, desenho clicável do DualSense, perfis por controle e menu na bandeja do Windows.
- **Removido** — a antiga Visão geral de um único controle e a navegação lateral global. Os ajustes e diagnósticos agora ficam dentro da página de cada dispositivo.
- **Corrigido** — o cadastro avisa quando encontra um controle já cadastrado e permite ativar o USB virtual sem refazer o cadastro.

A instalação em VM Windows limpa, a janela e o menu da bandeja passaram nos testes automatizados. Os novos ajustes e a reconexão ainda aguardam validação com um DualSense físico. [Notas completas da v0.3.0](https://github.com/roger1176/dsnative/releases/tag/v0.3.0) · [Testes](https://github.com/roger1176/dsnative/actions/runs/47415845139)

## Primeira conexão

1. Emparelhe o DualSense nas configurações de Bluetooth do Windows e deixe o cabo desconectado.
2. Execute o instalador. Ele instala o app para o usuário atual e verifica os drivers usbip-win2 e HidHide. Para instalar um driver ausente, é preciso internet e autorização de administrador. Reinicie se o instalador solicitar. O executável do DSNative é distribuído sem assinatura digital.
3. Abra o DSNative pelo menu Iniciar. Em **Adicionar controle**, aperte **X** no controle cujo LED branco estiver piscando e salve um nome para o dispositivo.
4. Abra o card do controle e clique em **Ativar USB virtual**. Aguarde a indicação de USB virtual ativo antes de abrir o jogo. Mantenha seus fones ou alto-falantes como saída padrão do Windows e do jogo.

O instalador de teste da 0.3.1 prepara a chave de inicialização do perfil do Windows se ela estiver ausente. O atualizador do HidHide usa essa chave durante a instalação. Se a instalação do HidHide ficar pendente por dois minutos, o DSNative mostra uma mensagem de recuperação. Feche a janela do DSNative e aguarde o instalador oficial terminar. Se ele continuar travado, reinicie o Windows, instale o HidHide pelo pacote oficial e tente novamente. [HidHide oficial](https://github.com/nefarius/HidHide/releases/tag/v1.5.230.0)

Abra um dispositivo e use a aba **Perfis** para criar, selecionar ou ajustar suas configurações. Cada DualSense tem seu próprio perfil ativo e começa com o perfil **Padrão**, com háptica nativa em 100%. A intensidade salva é aplicada na próxima ativação do USB virtual. Os cadastros existentes recebem o perfil padrão ao abrir a nova versão.

O botão **X** recolhe o DSNative para a bandeja do Windows e mantém a conexão virtual. Use o menu do ícone perto do relógio para **Abrir DSNative** ou **Sair**. Ao sair, o app encerra a ponte e restaura o filtro do controle.

## Interface do aplicativo

![Janela do DSNative no Windows, na tela Dispositivos, sem controles conectados](docs/images/dsnative-windows.png)

Captura da build de teste 0.3.1 no WebView2 em uma VM Windows sem controle físico. Em uma sessão com hardware, a Home lista os DualSense conectados por Bluetooth. Abra um card para ver a bateria disponível, ativar o USB virtual e acessar ajustes de botões, analógicos, gatilhos, háptica, iluminação e perfis do dispositivo. O painel **Diagnóstico** acompanha a conexão e mostra os gráficos separados de háptica nativa e vibração convencional dos últimos 60 segundos.

Na build de teste, a aba fixa **DSNative** abre o painel de dispositivos. Cada controle aberto ganha uma aba própria com o nome cadastrado. Use o **X da aba** para voltar ao painel ou fechar uma aba em segundo plano. A conexão permanece ativa ao fechar uma aba. Os ícones na barra abaixo das abas permitem voltar, avançar, atualizar a lista de dispositivos e abrir **Perfil** ou **Configurações**. O tema claro ou escuro é salvo por usuário do Windows. A janela fixa ajusta a interface à área útil do Windows.

O fundo da janela tem pequenos triângulos, círculos, xis e quadrados que se movem suavemente. As formas ficam estáticas quando o sistema está configurado para reduzir movimento.

## O que foi validado

| Recurso | Evidência |
| --- | --- |
| Alan Wake 2 por Bluetooth | Em um Predator com Windows 11 Pro, um DualSense padrão e HidHide, o jogador sentiu o efeito sem cabo. O jogo manteve sessões de áudio na saída habitual e no controle virtual. A ponte registrou 2.009 relatórios Bluetooth com efeito e zero comandos de vibração convencional. |
| Associação entre HID e áudio | O Windows enumerou o pai USB, HID, reprodução e captura no mesmo ContainerId. Sem ocultar o controle Bluetooth físico, o jogo encontrou dois controles e o endpoint virtual recebeu zero pacotes de áudio no ensaio. |
| Cadastro e conexão | O cadastro pelo LED e botão X, o salvamento do perfil e a restauração do filtro após desconectar foram exercitados com um controle físico. A seleção entre dois controles foi testada em simulação. A ponte atende um controle por sessão. |

A latência ponta a ponta, o teste de Alan Wake 2 com o endpoint de áudio desabilitado e a compatibilidade com outros PCs e jogos continuam em aberto. A captura virtual devolve silêncio. O encaminhamento de microfone, fone e alto-falante físicos ainda está planejado. [Condições, logs e limites dos ensaios](VALIDATION.md)

## Distribuição e desenvolvimento

A janela usa Microsoft Edge WebView2. O instalador verifica o SHA-256 dos pacotes oficiais de drivers que baixa e preserva os drivers compartilhados e os perfis locais ao desinstalar o app. A distribuição também inclui um ZIP portátil para quem já preparou os drivers. A partir da v0.2.0, o app exibe um aviso com link quando encontra uma versão mais nova com instalador no GitHub. O download é manual.

Para gerar os pacotes no Windows x64 com Python 3.13, execute `powershell -File scripts\Build-Windows.ps1`. Inclua `-InnoCompiler CAMINHO\ISCC.exe` para gerar também o instalador. Para executar os testes locais, use `python -m unittest discover -s tests -v` e `node --test tests/test_preview.cjs`. O GitHub Actions também verifica as janelas empacotadas no WebView2 e a instalação dos drivers em uma VM Windows. [Testes do projeto](https://github.com/roger1176/dsnative/actions/workflows/tests.yml)

Para explorar a interface com dados simulados em outro sistema, execute `python -m dsnative preview`. Os créditos do modelo 3D, dos descritores USB e das bibliotecas estão nos [avisos de terceiros](THIRD-PARTY-NOTICES.md).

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
