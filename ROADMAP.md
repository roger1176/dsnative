# Roadmap do DSNative

| Fase | Prioridade | Critério de conclusão |
| --- | --- | --- |
| 0. Pesquisa e desenho | P0 | Revisar fontes, licenças, alternativas, arquitetura e riscos. Versionar README, arquitetura e roadmap. |
| 1. Ponte USB composta de bancada | P0 | Testes automatizados de descritores, relatórios, CRC, URBs, cancelamento e reconexão. No Windows 11 x64, enumerar 054C:0CE6 como dispositivo composto, verificar associação HID e áudio no ContainerId, ler botões, toque e movimento e demonstrar, em pelo menos um título com suporte nativo, efeitos HID que chegaram fisicamente ao controle. Comparar com USB direto. |
| 2. Háptica HD | P0 | Confirmar a abertura do fluxo isócrono e a atuação bilateral com sinal conhecido e em Alan Wake 2 e em Assassin’s Creed Mirage, conforme o [roteiro de bancada](VALIDATION.md). Medir atraso ponta a ponta, jitter, falhas e recuperação durante 30 minutos em pelo menos dois adaptadores. Comparar saída com USB direto e testar transição entre modos. |
| 3. Robustez e escala | P1 | Reconexão em suspensão, desligamento e reinício do driver, dois controles com identidades distintas e 20 ciclos de reconexão. HidHide aplicado somente às instâncias elegíveis, com restauração após falha e preservação da configuração de terceiros. Medir p50/p95/p99, CPU, memória e perda de relatórios. |
| 4. Produto desktop | P1 | Visão geral, Controles, Emulação, Feedback háptico, Gatilhos adaptáveis, Perfis, Diagnósticos, Configurações e Sobre. Tela principal com estado físico e virtual, bateria e saúde. Temas claro e escuro, azul elétrico, ícone próprio, animações discretas, layout adaptável, bandeja, inicialização opcional, pt-BR e en-US. Validar teclado e leitores de tela. |
| 5. Distribuição | P1 | Gerar DSNative.exe e instalador próprio assinados. Testar instalação online e offline, atualização e reversão, operação como usuário comum, remoção assistida e Windows com Secure Boot e HVCI. Publicar licenças, SBOM e matriz real de compatibilidade. |
| 6. Áudio e expansão | P2 | Avaliar alto-falante, fone e microfone separadamente. Validar formato, consentimento, qualidade, latência e convivência com a háptica. Avaliar Edge e Windows 11 ARM64. |

## Critérios para a primeira versão para usuários

- Em uma instalação limpa de Windows 11 x64, o usuário instala, abre e conecta um DualSense padrão pela interface. O instalador inclui o runtime do aplicativo e verifica as dependências. O uso diário ocorre pela interface com privilégios de usuário comum.
- A interface explica o que fazer quando o controle está desligado, o Bluetooth está indisponível, falta um driver, existe outro gerenciador de controles ou é necessário reconectar o DualSense. A bateria e o estado de conexão refletem o dispositivo real.
- Após fechar o app, interromper a ponte ou reiniciar o PC, a porta virtual e as alterações no HidHide são verificadas. Configurações feitas por outros aplicativos são preservadas.
- O primeiro uso é testado com pessoas em uma instalação limpa. A navegação por teclado, a leitura dos estados e as instruções de recuperação são verificadas antes da distribuição. Depois de instalado, o DSNative funciona offline e dispensa cadastro e assinatura.
- A matriz de teste registra instalações limpas em PCs Intel e AMD, diferentes adaptadores Bluetooth e as versões do Windows qualificadas. Windows ARM64 e DualSense Edge entram como alvos separados após validação.

O pacote portátil e o instalador de teste Windows x64 incluem o runtime. O instalador baixa e verifica os drivers oficiais quando eles faltam. A janela cadastra um DualSense por vez, pisca o LED branco, confirma pelo botão **X** e salva o perfil local. A emulação de dois controles ao mesmo tempo e a homologação em computadores físicos continuam nas fases 3 e 5.

## Protocolo de bancada

1. Registrar build do Windows, estado de segurança, versão assinada do driver, firmware e adaptador BT. Usar um DualSense padrão e um título com suporte nativo conhecido em USB.
2. Registrar a linha de base em USB físico. Repetir em Bluetooth direto e com a ponte. Usar o suporte nativo do jogo e confirmar que nenhuma camada Steam Input está convertendo o controle.
3. Verificar VID/PID, instância USB virtual, modo de entrada, gatilho esquerdo e direito, rumble e cor. Repetir ao desligar e religar o controle. Registrar entradas duplicadas antes e depois de configurar HidHide manualmente.
4. No dispositivo composto, identificar o endpoint de reprodução que o Windows enumerou. Verificar um pulso em cada canal de atuador, silenciamento e efeito nativo do jogo. Comparar capturas e medições com a linha de base USB. Atribuir resultados ao modo e ao hardware testados.
5. Verificar desligamento e remoção da porta virtual, restauração da configuração do filtro e funcionamento de outros dispositivos USB. Classificar cada resultado como implementado, simulado ou validado em hardware com evidência reproduzível.
