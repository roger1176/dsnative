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

## Protocolo de bancada

1. Registrar build do Windows, estado de segurança, versão assinada do driver, firmware e adaptador BT. Usar um DualSense padrão e um título com suporte nativo conhecido em USB.
2. Registrar a linha de base em USB físico. Repetir em Bluetooth direto e com a ponte. Usar o suporte nativo do jogo e confirmar que nenhuma camada Steam Input está convertendo o controle.
3. Verificar VID/PID, instância USB virtual, modo de entrada, gatilho esquerdo e direito, rumble e cor. Repetir ao desligar e religar o controle. Registrar entradas duplicadas antes e depois de configurar HidHide manualmente.
4. No dispositivo composto, identificar o endpoint de reprodução que o Windows enumerou. Verificar um pulso em cada canal de atuador, silenciamento e efeito nativo do jogo. Comparar capturas e medições com a linha de base USB. Atribuir resultados ao modo e ao hardware testados.
5. Verificar desligamento e remoção da porta virtual, restauração da configuração do filtro e funcionamento de outros dispositivos USB. Classificar cada resultado como implementado, simulado ou validado em hardware com evidência reproduzível.
