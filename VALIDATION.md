# Validação de háptica nativa no Windows 11

**Títulos prioritários.** A háptica de Alan Wake 2 (Epic Games Store) foi confirmada no DualSense físico por Bluetooth durante o ensaio com HidHide abaixo. Assassin’s Creed Mirage fica como segundo título de comparação e ainda precisa de um ensaio no DSNative. A Remedy documenta háptica DualSense no PC e efeitos em itens de cura e arremessáveis na atualização de aniversário. [Notas de Alan Wake 2](https://www.alanwake.com/story/alan-wake-2-update-notes/), [DualSense Companion](https://github.com/vingt-2/dualsense-companion/tree/6840578dcd6e69eff7c678e4cbce12249cb9e777).

## Associação HID e áudio

O DSNative apresenta um único VID/PID e uma única configuração USB com as interfaces de controle de áudio (0), reprodução (1), captura (2) e HID (3). O cabeçalho AudioControl vincula as interfaces de streaming à mesma função. A classe do dispositivo e as interfaces seguem o DualSense USB padrão para permitir que o pai composto USBCCGP enumere as funções. Os endpoints criados pelo Windows resultam da topologia de áudio exposta pelo driver de classe. O DSNative verifica a estrutura em testes automatizados e fornece um diagnóstico para verificar ancestry e ContainerId após a enumeração real. [USBCCGP e dispositivos compostos](https://learn.microsoft.com/en-us/windows-hardware/drivers/hid/plug-and-play-support), [IDs de contêiner USB](https://learn.microsoft.com/en-us/windows-hardware/drivers/install/how-usb-devices-are-assigned-container-ids), [AudioEndpointBuilder](https://learn.microsoft.com/en-us/windows-hardware/drivers/audio/audio-endpoint-builder-algorithm).

A Remedy confirma as funcionalidades, porém a documentação pública consultada deixa o algoritmo de seleção de endpoint do Alan Wake 2 indeterminado. Em software Win32, é possível enumerar endpoints Core Audio e consultar suas propriedades. O roteiro usa a árvore PnP para confirmar a associação no sistema e comportamento A/B para confirmar a seleção prática. Uma coleta complementar pode consultar as sessões do endpoint via Core Audio e correlacionar o PID do jogo. Um descritor correto e um nome de produto igual aos do controle são evidências da identidade anunciada. A seleção pelo jogo exige o ensaio. [Propriedades Core Audio](https://learn.microsoft.com/en-us/windows/win32/coreaudio/device-properties), [IAudioSessionControl2::GetProcessId](https://learn.microsoft.com/en-us/windows/win32/api/audiopolicy/nf-audiopolicy-iaudiosessioncontrol2-getprocessid).

## Roteiro Alan Wake 2

1. Registre build do Windows, versão do jogo e do usbip-win2, firmware e adaptador Bluetooth. Use um controle padrão. Desative outras camadas de mapeamento de controle para o ensaio. Mantenha o headset ou alto-falante habitual como saída padrão do Windows e do jogo, e confirme essa escolha depois de conectar cada dispositivo.
2. Faça a linha de base por USB físico. No mesmo save e nas mesmas opções de controle, repita um efeito de arma, o uso de um item de cura e o uso de um arremessável. Registre os efeitos sentidos e a resistência dos gatilhos em colunas distintas.
3. Desconecte o cabo, conecte o controle via Bluetooth, inicie a ponte com `bridge --trace-log dsnative-audio.log` e importe o dispositivo. Antes de iniciar o jogo, execute `python -m dsnative diagnose --trace-log dsnative-audio.log` no mesmo ambiente Python para verificar o driver, o pai composto virtual e o agrupamento de funções. Confira os endpoints de reprodução e captura em **Configurações → Sistema → Som**. A captura virtual emite silêncio durante o protótipo.
4. Abra o jogo e repita a mesma sequência. Registre as janelas de log entre os eventos. Procure incrementos em URBs e quadros de reprodução, picos nos canais 3 e 4 e relatórios Bluetooth 0x32 com efeito. Registre rumble HID e gatilhos separadamente. Se o endpoint abrir com silêncio contínuo, o stream aberto comprova apenas a abertura.
5. Faça um controle negativo com o endpoint de reprodução do DualSense desabilitado, preservando o áudio principal e o HID. Reinicie o jogo, repita um evento que teve efeito em 0x32 e restaure o endpoint ao terminar. Registre se o efeito nativo desaparece, se o gatilho mantém a resistência e se aparece rumble alternativo. Repita após religar o controle e confirme que o endpoint permanece associado.
6. Passe o teste de háptica nativa quando o efeito da linha de base for reproduzível fisicamente, houver atividade nos canais de atuadores e transmissão 0x32 nos eventos correspondentes, e o controle negativo confirmar a dependência da função de áudio. Para medir latência, use timestamps e sensor físico no atuador, com uma referência sincronizada do evento.

## Diagnósticos

| Evidência | Interpretação |
| --- | --- |
| Raiz USB, HID e Media com ContainerId comum e dois endpoints | O Windows agrupou as funções virtuais. |
| `alt OUT/IN`, `URBs OUT`, `pacotes OUT`, `quadros OUT` | Alternates ativos e volume de PCM entregue pelo cliente USB/IP. Contadores cumulativos. |
| `pico C3/C4` | Pico nos canais de atuadores na janela de cinco segundos. Canais 1 e 2 são descartados. Encaminhar manualmente a mixagem principal ao controle invalidaria a comparação de origem. |
| `0x32 enviados`, `com efeito`, `descartes` | Escritas Bluetooth aceitas pelo HIDAPI, envios com amostras e blocos descartados por pressão da fila ou encerramento do fluxo. A atuação física é medida separadamente. |
| `perdas OUT` | Pacotes isócronos de reprodução identificados pelo DSNative que chegaram vazios, com formato inválido, fora do limite da fila ou durante uma interrupção do enlace. Um pacote vazio preserva 1 ms com silêncio. |
| `rumble HID` | Comandos que selecionam a vibração convencional. Eles trafegam em HID 0x31, em um caminho independente do PCM. |

Os logs não gravam PCM e o servidor USB/IP não recebe o PID de origem. Atribua o tráfego ao jogo por comparação entre cenários e, quando necessário, por inspeção das sessões Core Audio. Os testes automatizados usam PCM sintético e um cliente USB/IP em loopback para verificar formato, canais, independência do rumble, captura silenciosa e escrita no transporte Bluetooth simulado.

## Resultado de bancada em 1º de dezembro de 2026

| Ambiente e teste | Resultado observado |
| --- | --- |
| Windows 11 Pro x64 build 26300, Python 3.13, usbip-win2 0.9.8.1 | 21 testes da ponte e 7 da prévia aprovados no Predator. O hash do instalador e as assinaturas dos catálogos UDE e filtro foram verificados. O attach funcionou na mesma sessão, antes do reinício solicitado pelo instalador. |
| DualSense físico | Entrada HID recebida via cabo USB e via Bluetooth. O relatório Bluetooth completo tinha ID 0x31 e 78 bytes. |
| Dispositivo virtual | Windows agrupou o pai USB, HID, Media, saída e captura no mesmo ContainerId. O HID virtual forneceu um relatório USB com ID 0x01. |
| Sinal de bancada no endpoint virtual | Sinal PCM de quatro canais com C1/C2 em silêncio e um pulso em cada canal de atuação. O log registrou 1.140 pacotes OUT, picos C3/C4 de 5.101/5.101 e 50 escritas 0x32 com efeito, sem rumble HID nem perdas OUT registradas no ensaio. |
| Repetição com o DualSense na mão | O usuário confirmou que sentiu a háptica. O log registrou 1.100 pacotes OUT, 50 escritas 0x32 com efeito, 2 descartes de blocos hápticos e zero rumble HID ou perdas OUT. A confirmação ao toque não mediu os atuadores individualmente nem a latência. |
| Primeira rodada de Alan Wake 2 | Core Audio mostrou uma sessão do processo no endpoint do DualSense. O log registrou 3.012 escritas `0x32` com efeito e zero comandos de rumble HID. O jogador relatou vibração no menu e disse que o áudio principal parecia estar roteado ao DualSense. É preciso repetir com o áudio principal nos fones ou alto-falantes para atribuir o efeito à háptica do jogo. |
| Alan Wake 2 por cabo USB | Core Audio mostrou sessões ativas do jogo tanto no DualSense físico quanto na saída multimídia padrão. O DualSense físico estava fora das funções de áudio padrão de multimídia e comunicação, e o USB/IP não tinha porta anexada. O jogador confirmou que sentiu o efeito no controle por cabo. |
| Alan Wake 2 por Bluetooth com o USB virtual, sem HidHide | O jogo iniciou depois do attach. O Windows mostrou dois controles, Bluetooth físico e USB virtual. Core Audio encontrou uma sessão ativa do jogo apenas na saída multimídia padrão. O dispositivo virtual registrou zero pacotes de áudio e o jogador não sentiu o efeito. |
| Alan Wake 2 por Bluetooth com HidHide 1.5.230 | O filtro ocultou a entrada Bluetooth física para processos comuns e permitiu à ponte continuar lendo o controle. Um processo comum leu apenas o HID USB virtual. Core Audio confirmou sessões ativas do jogo no DualSense virtual e na saída multimídia padrão. O jogador confirmou que sentiu a háptica sem cabo. A sessão registrou atividade em C3/C4, 172.830 pacotes OUT e 2.009 relatórios `0x32` com efeito, com zero comandos de rumble HID, perdas OUT ou descartes Bluetooth registrados. Ao encerrar, a porta virtual foi removida e a configuração original do HidHide foi conferida. A latência ponta a ponta e o controle negativo com o endpoint desabilitado ficam pendentes. |
| Conexão gerenciada no Predator | Com os drivers oficiais já instalados, o executável de teste selecionou o controle Bluetooth, verificou o isolamento, escolheu uma porta TCP local e anexou o dispositivo virtual. No encerramento, a comparação das configurações confirmou a restauração do HidHide, a remoção da porta e a exclusão do registro de recuperação. |
| Janela de desenvolvimento no Predator | O teste acionou **Conectar** com o DualSense desligado e fechou a janela durante a espera. Com o controle Bluetooth ligado, a janela exibiu 20% de bateria, USB virtual ativo e háptica aguardando sinal. O fechamento removeu a porta virtual e o registro de recuperação e restaurou o HidHide. O ensaio da janela foi feito com o jogo fechado. |
| Assassin’s Creed Mirage | Pendente. |

## Cadastro e distribuição

| Teste | Resultado observado |
| --- | --- |
| Cadastro de controle no Predator | A janela registrou a procura, a escrita do LED branco, a pressão de **X** e o salvamento de um perfil temporário. O perfil ficou selecionado após salvar. HidHide e portas USB foram conferidos antes e depois. Havia um DualSense físico disponível. A escolha entre dois controles foi exercitada em simulação. |
| Pacote Windows x64 | Os hashes SHA-256 do ZIP e do instalador conferiram após a cópia para o Mac. Em uma sessão de usuário sem elevação, o instalador de teste instalou o app, o executável empacotado abriu e fechou a janela, e o desinstalador removeu o app e seu registro. O Predator já tinha os drivers instalados. |
| Ponte empacotada sem elevação | O Predator conectou com descoberta automática e com um perfil de teste carregado do disco. A ponte reportou bateria e USB virtual ativo. Nas duas sessões, o encerramento restaurou o HidHide e as portas USB. |
| Restauração do ZIP | O pacote portátil foi extraído para um diretório separado, e o executável encontrou a prévia HTML incluída. |
| Testes automatizados | 46 testes Python passaram no Mac e no Windows. Oito testes da prévia passaram, incluindo a troca de candidato e o salvamento do perfil simulado. |
