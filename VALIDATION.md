# Validação de háptica nativa no Windows 11

**Títulos prioritários.** Alan Wake 2 (Epic Games Store) é o teste principal do dispositivo composto. Assassin’s Creed Mirage é o segundo título de comparação, pois o DualSense Companion documenta um ensaio em Windows 11. Nas notas oficiais da atualização de aniversário, a Remedy lista háptica DualSense no PC e efeitos em itens de cura e arremessáveis. O estado atual de ambos os títulos no DSNative é **pendente de teste em hardware**. [Notas de Alan Wake 2](https://www.alanwake.com/story/alan-wake-2-update-notes/), [DualSense Companion](https://github.com/vingt-2/dualsense-companion/tree/6840578dcd6e69eff7c678e4cbce12249cb9e777).

## Associação HID e áudio

O DSNative apresenta um único VID/PID e uma única configuração USB com as interfaces de controle de áudio (0), reprodução (1), captura (2) e HID (3). O cabeçalho AudioControl vincula as interfaces de streaming à mesma função. A classe do dispositivo e as interfaces seguem o DualSense USB padrão para permitir que o pai composto USBCCGP enumere as funções. Os endpoints criados pelo Windows resultam da topologia de áudio exposta pelo driver de classe. O DSNative verifica a estrutura em testes automatizados e fornece um diagnóstico para verificar ancestry e ContainerId após a enumeração real. [USBCCGP e dispositivos compostos](https://learn.microsoft.com/en-us/windows-hardware/drivers/hid/plug-and-play-support), [IDs de contêiner USB](https://learn.microsoft.com/en-us/windows-hardware/drivers/install/how-usb-devices-are-assigned-container-ids), [AudioEndpointBuilder](https://learn.microsoft.com/en-us/windows-hardware/drivers/audio/audio-endpoint-builder-algorithm).

A Remedy confirma as funcionalidades, porém a documentação pública consultada deixa o algoritmo de seleção de endpoint do Alan Wake 2 indeterminado. Em software Win32, é possível enumerar endpoints Core Audio e consultar suas propriedades. O roteiro usa a árvore PnP para confirmar a associação no sistema e comportamento A/B para confirmar a seleção prática. Uma coleta complementar pode consultar as sessões do endpoint via Core Audio e correlacionar o PID do jogo. Um descritor correto e um nome de produto igual aos do controle são evidências da identidade anunciada. A seleção pelo jogo exige o ensaio. [Propriedades Core Audio](https://learn.microsoft.com/en-us/windows/win32/coreaudio/device-properties), [IAudioSessionControl2::GetProcessId](https://learn.microsoft.com/en-us/windows/win32/api/audiopolicy/nf-audiopolicy-iaudiosessioncontrol2-getprocessid).

## Roteiro Alan Wake 2

1. Registre build do Windows, versão do jogo e do usbip-win2, firmware e adaptador Bluetooth. Use um controle padrão. Desative outras camadas de mapeamento de controle para o ensaio. Mantenha o headset ou alto-falante habitual como saída padrão do Windows e do jogo, e confirme essa escolha depois de conectar cada dispositivo.
2. Faça a linha de base por USB físico. No mesmo save e nas mesmas opções de controle, repita um efeito de arma, o uso de um item de cura e o uso de um arremessável. Registre os efeitos sentidos e a resistência dos gatilhos em colunas distintas.
3. Desconecte o cabo, conecte o controle via Bluetooth, inicie o DSNative com `bridge --trace-audio` e importe o dispositivo. Antes de iniciar o jogo, execute `.\scripts\Inspect-DualSenseAudio.ps1` para verificar o pai composto virtual e o agrupamento de funções. Confira os endpoints de reprodução e captura em **Configurações → Sistema → Som**. A captura virtual emite silêncio durante o protótipo.
4. Abra o jogo e repita a mesma sequência. Registre as janelas de log entre os eventos. Procure incrementos em URBs e quadros de reprodução, picos nos canais 3 e 4 e relatórios Bluetooth 0x32 com efeito. Registre rumble HID e gatilhos separadamente. Se o endpoint abrir com silêncio contínuo, o stream aberto comprova apenas a abertura.
5. Faça um controle negativo com o endpoint de reprodução do DualSense desabilitado, preservando o áudio principal e o HID. Reinicie o jogo, repita um evento que teve efeito em 0x32 e restaure o endpoint ao terminar. Registre se o efeito nativo desaparece, se o gatilho mantém a resistência e se aparece rumble alternativo. Repita após religar o controle e confirme que o endpoint permanece associado.
6. Passe o teste de háptica nativa quando o efeito da linha de base for reproduzível fisicamente, houver atividade nos canais de atuadores e transmissão 0x32 nos eventos correspondentes, e o controle negativo confirmar a dependência da função de áudio. Para medir latência, use timestamps e sensor físico no atuador, com uma referência sincronizada do evento.

## Diagnósticos

| Evidência | Interpretação |
| --- | --- |
| Raiz USB, HID e Media com ContainerId comum e dois endpoints | O Windows agrupou as funções virtuais. |
| `alt OUT/IN`, `URBs OUT`, `pacotes OUT`, `quadros OUT` | Alternates ativos e volume de PCM entregue pelo cliente USB/IP. Contadores cumulativos. |
| `pico C3/C4` | Pico nos canais de atuadores na janela de cinco segundos. Canais 1 e 2 são descartados. Encaminhar manualmente a mixagem principal ao controle invalidaria a comparação de origem. |
| `0x32 enviados`, `com efeito`, `descartes` | Escritas Bluetooth aceitas pelo HIDAPI, envios com amostras e blocos descartados por pressão da fila. A atuação física é medida separadamente. |
| `rumble HID` | Comandos que selecionam a vibração convencional. Eles trafegam em HID 0x31, em um caminho independente do PCM. |

Os logs não gravam PCM e o servidor USB/IP não recebe o PID de origem. Atribua o tráfego ao jogo por comparação entre cenários e, quando necessário, por inspeção das sessões Core Audio. Os testes automatizados usam PCM sintético e um cliente USB/IP em loopback para verificar formato, canais, independência do rumble, captura silenciosa e escrita no transporte Bluetooth simulado.
