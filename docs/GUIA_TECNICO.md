# PC CONTROL · Guia técnico

[← Voltar à apresentação do projeto](../README.md)

Aplicativo desktop de monitoramento, inventário e diagnóstico local para Windows 10/11, feito em Python e PySide6. Interface em português, tema escuro, gráficos ao vivo, indicadores circulares, histórico SQLite e exportações.

## Arquitetura

```text
pc monitor/
├── PC CONTROL.cmd            # Iniciar sem console
├── instalar.ps1              # Criar ambiente e instalar dependências
├── gerar_executavel.ps1      # Empacotamento opcional com PyInstaller
├── run.py                   # Entrada para execução e inicialização automática
├── pyproject.toml
├── requirements.txt
├── pccontrol/
│   ├── app.py               # QApplication, trava de instância e logs
│   ├── config.py            # Configuração JSON e integração de startup
│   ├── storage.py           # SQLite, agregações, retenção e resultados
│   ├── diagnostics.py       # Regras explicáveis, cobertura e alertas
│   ├── benchmarks.py        # Testes limitados e canceláveis
│   ├── reports.py           # PDF, CSV e inventário JSON
│   ├── workers.py           # Coleta periódica e tarefas em segundo plano
│   ├── collectors/
│   │   ├── system.py        # psutil e API de memória do Windows
│   │   ├── hardware.py      # NVML, sensores WMI e SMART
│   │   ├── windows.py       # Ponte PowerShell, eventos, boot e ICMP
│   │   ├── inventory.ps1    # Inventário CIM/WMI e Storage Management
│   │   └── sensors.ps1      # LibreHardwareMonitor/OpenHardwareMonitor
│   └── ui/
│       ├── window.py        # Navegação, bandeja e coordenação das ações
│       ├── widgets.py       # Cards, gráficos, tabelas e indicadores
│       ├── theme.py         # Temas e ícones vetoriais próprios
│       ├── monitor_pages.py
│       ├── management_pages.py
│       └── settings_page.py
├── tests/test_core.py
└── tools/verify_app.py       # Integração com hardware real e captura da tela
```

A interface roda na thread principal. Uma `QThread` coleta as métricas rápidas; outra consulta sensores externos a cada 5 segundos, e uma terceira consulta processos a cada 3 segundos, sem atrasar o monitoramento geral. Inventário, SMART, eventos, ping, relatórios e consultas de histórico usam tarefas em `QThreadPool`. O teste de CPU cria processos Python independentes, limitados a 16 workers e somente após o comando do usuário. Comunicação com a interface ocorre por sinais/slots.

As taxas são calculadas pela diferença entre contadores usando relógio monotônico. A primeira leitura de uma taxa fica indisponível até existir uma segunda amostra. O histórico é gravado a cada 5 segundos, com conexões SQLite independentes por operação, WAL e consultas agregadas para limitar a quantidade de pontos da interface.

## Instalação e execução

Requisitos: Windows 10/11 de 64 bits, Python **3.12 ou superior**, pip e conexão para baixar as dependências. Recomendado Python 3.13 de [python.org](https://www.python.org/downloads/windows/). A execução normal não exige administrador.

Abra PowerShell na pasta do projeto:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\instalar.ps1
```

Isso cria `.venv` na pasta do projeto. A opção `ExecutionPolicy` se aplica somente à execução desse comando; não muda a política persistente do Windows.

Depois, abra **PC CONTROL.cmd** com dois cliques. Também é possível executar pelo terminal:

```powershell
.\.venv\Scripts\python.exe -m pccontrol
```

Instalação manual alternativa:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pccontrol
```

Se `python` ou `py` abrir a Microsoft Store, use o caminho completo do Python instalado. O instalador fornecido procura instalações locais e evita esse alias.

## Telas e recursos

| Tela | Recursos implementados |
| --- | --- |
| Visão geral | Nome, SO/build, CPU/GPU, memória, capacidade lógica, temperatura disponível, uptime, processos, gráficos de CPU/GPU/RAM, tráfego e cards selecionáveis. |
| Processador | Modelo, fabricante, arquitetura, núcleos/threads, cache fornecido pelo firmware, uso por thread, frequência, energia e temperatura quando acessíveis, máximas da sessão e gráficos. |
| Placa de vídeo | Seleção por GPU; utilização, VRAM, clocks, potência, temperatura, ventoinha, controlador de memória e driver conforme a fonte suporta. |
| Memória | Memória física, disponível, usada, cache, commit real via `GetPerformanceInfo`, paginação quando acessível e módulos com slots, fabricante, capacidade, tipo e velocidade. |
| Armazenamento | Discos físicos, volumes, ocupação, E/S por dispositivo quando o Windows expõe os contadores, firmware, tipo de mídia/barramento, saúde da controladora e consulta SMART detalhada. |
| Rede e internet | Adaptadores, IPv4/IPv6/MAC, gateway/DNS, estado, velocidade do link, tráfego, contadores acumulados e teste manual de latência/perda ICMP. |
| Processos | Pesquisa literal por nome/PID/usuário/caminho, ordenação numérica, CPU/RAM/E/S, tempo ativo, detalhes e encerramento confirmado. |
| Inventário | Placa-mãe, BIOS, CPU, GPUs, RAM, discos, rede, monitores/resolução/refresh reportados, USB, áudio e bateria; pesquisa e exportação JSON. |
| Temperaturas | Sensores acessíveis, estado por limiar, máximo da sessão, gráfico selecionável e limites gerais/individuais. |
| Diagnóstico | Notas por categoria com cobertura, descrição, gravidade, possível causa e recomendação; consulta manual de eventos e duração de boot registrada pelo Windows. |
| Benchmarks | CPU, cópia de memória, leitura/escrita temporária de disco e amostra de download HTTPS; cancelamento, telemetria durante o teste, histórico e comparação gráfica. |
| Histórico e relatórios | Períodos de 1 h, 24 h, 7 d ou 30 d, comparação com período anterior, médias/picos, histórico selecionável por sensor térmico, PDF com inventário e gráfico, CSV de métricas e CSV de temperaturas. |
| Configurações | Escuro/claro, destaque, intervalo de 0,5–10 s, °C/°F, gráficos, alertas, duração, retenção, cards, bandeja e inicialização opcional com o Windows. |

As séries dos gráficos de detalhe começam ao visitar a tela. O histórico SQLite reúne as métricas gerais enquanto o aplicativo está aberto, independentemente da tela selecionada. Não há serviço oculto de coleta após encerrar o programa.

## Fontes de dados e limites reais

**Não há modo de demonstração nem valores de monitoramento simulados.** `—`, “Não disponível” ou uma mensagem de limitação indicam ausência de leitura. Informações estáticas são identificadas como inventário; métricas periódicas são identificadas como leituras ao vivo.

- **CPU/RAM/processos/volumes/rede:** [psutil](https://psutil.readthedocs.io/). Alguns contadores podem estar desativados, especialmente paginação e E/S de disco; o aplicativo trata a falha individualmente e mantém as demais leituras. Não habilita contadores nem executa `diskperf` por conta própria.
- **NVIDIA:** [NVML](https://docs.nvidia.com/deploy/nvml-api/index.html), por `nvidia-ml-py`, usando o driver instalado. A API pode negar métricas específicas ou retornar “não suportado”.
- **AMD/Intel e sensores adicionais:** [LibreHardwareMonitor](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor) ou [OpenHardwareMonitor](https://openhardwaremonitor.org/), consultados pelos namespaces WMI correspondentes. A detecção de GPUs por WMI funciona independentemente da disponibilidade de telemetria. O aplicativo não inclui nem instala o driver desses projetos.
- **Inventário:** CIM/WMI e `Get-PhysicalDisk`. Firmware pode omitir campos. VRAM não é inferida de `Win32_VideoController.AdapterRAM`, evitando o limite/imprecisão desse campo em placas modernas. Cache L1 e TDP não são estimados; aparecem indisponíveis quando nenhuma fonte os fornece.
- **Frequências:** o Windows/firmware pode fornecer clock nominal ou uma leitura global, em vez de clocks individuais. Apenas frequências efetivamente retornadas são exibidas. Para RAM, a interface usa `ConfiguredClockSpeed`, com a unidade MHz definida pelo [provedor WMI da Microsoft](https://learn.microsoft.com/en-us/windows/win32/cimwin32prov/win32-physicalmemory), sem converter arbitrariamente para MT/s nem inferir timings. Zero significa leitura desconhecida.
- **SMART:** [smartmontools](https://www.smartmontools.org/), comando `smartctl`. A interface lê JSON e atributos completos. Para NVMe, unidades gravadas são convertidas conforme unidades SMART de 512.000 bytes; contadores ATA específicos de fabricante permanecem na árvore, sem conversão arbitrária. “Healthy” da controladora e “SMART aprovado” não garantem ausência de falhas.
- **Temperaturas:** indisponíveis sem sensores compatíveis. A temperatura máxima geral é a maior entre os sensores lidos; não é uma temperatura única calculada para o PC. Limites padrão são ajustáveis e precisam ser conferidos nas especificações do componente. Máximas por sensor na central térmica são da sessão; o histórico persistido conserva a máxima geral de cada amostra e as leituras individuais de todos os sensores térmicos disponíveis. A tela Histórico permite selecionar cada sensor, inclusive sensores de sessões anteriores.
- **Processos:** CPU segue a capacidade total da máquina (0–100%), enquanto psutil pode fornecer 100% por thread. No Windows, E/S de processo pode incluir operações além de disco. Rede individual não é atribuída sem ETW/rastreamento adicional; o campo é explicitamente indisponível. Processos críticos e o próprio aplicativo são protegidos. A identidade inclui a data de criação para evitar encerrar um PID reutilizado. Processos de outros usuários podem negar acesso.
- **Rede:** taxas são tráfego efetivo do adaptador em bytes/s; não uma medição contínua da capacidade da internet. VPNs/interfaces virtuais podem duplicar o agregado. ICMP é um teste manual com amostra pequena e pode ser bloqueado. Ausência de resposta não prova falha de internet. O teste de download usa até 5 MB da Cloudflare e não mede upload.
- **Discos:** espaço disponível é por volume lógico. Discos com RAID, Storage Spaces, partições sem montagem e volumes compartilhados não permitem inferir soma de capacidade física única a partir dos volumes. Contadores de E/S representam a inicialização/contagem do sistema, não o total de gravação da vida do SSD.
- **Diagnóstico:** regras locais explicáveis, sem previsão de falha ou modelos treinados. Categorias sem dados não entram na média. O software não afirma que drivers estão desatualizados sem consultar um catálogo oficial; mostra as versões. Eventos históricos e alertas SMART manuais devem ser interpretados com o horário da consulta.

### Habilitar sensores opcionais

1. Baixe LibreHardwareMonitor de sua página oficial e execute-o separadamente.
2. Habilite o provedor WMI, se a versão oferecer essa configuração. O namespace `root/LibreHardwareMonitor` precisa estar acessível; alternativamente `root/OpenHardwareMonitor`.
3. Aguarde a próxima leitura (até 5 segundos). Permissões e suporte variam por placa-mãe e driver; alguns sensores só aparecem se o provedor estiver executando como administrador.
4. Para SMART, instale smartmontools e disponibilize `smartctl` no `PATH` ou no caminho padrão `C:\Program Files\smartmontools\bin`. Clique **Consultar SMART**. Algumas controladoras exigem administrador; a falha é exibida, sem elevação automática.

Sensores em falha ou sem atualização por 20 segundos deixam de ser tratados como leituras atuais. Nenhuma ausência de sensor é transformada em diagnóstico de superaquecimento.

## Benchmarks e alterações no sistema

Nenhum benchmark é executado automaticamente. Há confirmação antes de iniciar e botão de cancelamento.

- CPU: aritmética de ponto flutuante em 1–16 processos, duração configurável de 3–60 s. A unidade é operações deste teste por segundo, sem equivalência com benchmarks comerciais.
- Memória: cópias NumPy em dois buffers de no máximo 64 MiB cada e ajustados à memória disponível; cache influencia o resultado.
- Disco: arquivo temporário novo de 64 MiB na pasta escolhida, removido ao concluir/cancelar; mínimo de 256 MiB livres, até 512 MiB escritos e 2 GiB lidos. Ao atingir o limite, a etapa termina antes da duração. O cache do Windows influencia especialmente a leitura. Não altera arquivos existentes nem acessa setores brutos.
- Rede: HTTPS para `speed.cloudflare.com`, até 5.000.000 bytes; conexão e TLS entram no tempo. Uma operação de rede em andamento pode aguardar até o timeout mesmo após cancelar. Pode consumir franquia.

O encerramento de processos exige seleção e confirmação. Não existe encerramento automático, instalação de drivers, limpeza de arquivos de usuário, overclock, alteração de energia, firmware ou registro do sistema fora da opção de inicialização.

Ao salvar **Iniciar com o Windows**, somente a entrada `PC CONTROL` em `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` é criada/removida. Desmarcar e salvar desativa a integração. Se mover a pasta, desative e ative novamente para renovar o caminho.

Fechar a janela minimiza para a bandeja quando essa preferência está ativa e a bandeja existe. Para encerrar, use **Sair** no menu da bandeja, ou desative a preferência. O encerramento aguarda coletores e tarefas em andamento sem destruir threads ativas.

## Dados, privacidade e relatórios

Por padrão, arquivos ficam em `%LOCALAPPDATA%\PC CONTROL`:

- `settings.json`: preferências com gravação atômica;
- `monitor.sqlite3`: amostras, inventário, alertas e benchmarks;
- `pccontrol.log`: log rotativo de até 2 MB, com dois arquivos anteriores;
- `app.lock`: controle de instância única.

Retenção padrão de amostras e alertas: 30 dias, configurável entre 1 e 365 dias. Benchmarks mantêm resultados locais; a interface lista os 100 mais recentes. O inventário guarda apenas a última consulta. A limpeza de amostras solicita confirmação; a coleta continua e pode salvar uma nova amostra logo depois.

Relatórios podem incluir nome do computador, IPs, caminhos de executáveis e números de série fornecidos pelo firmware. Revise esses dados antes de compartilhar. O aplicativo não envia telemetria. As únicas conexões externas iniciadas pelo aplicativo são testes de rede solicitados pelo usuário.

CSV usa UTF-8 com BOM, datas locais ISO, timestamp Unix e unidades originais: percentuais, bytes/s, MHz e °C. O botão **CSV de temperaturas** exporta as leituras individuais com ID, componente, nome do sensor e valor em °C. Valores indisponíveis são vazios, sem preenchimento com zero. PDF usa temperaturas em °C e inclui a cobertura do diagnóstico; a preferência °F aplica-se aos indicadores e gráficos da interface. Descrições de diagnóstico e dados brutos SMART mantêm suas unidades explícitas em °C. O JSON preserva o inventário completo e a identificação das fontes.

Para escolher outra pasta de dados, defina `PC_CONTROL_DATA_DIR` antes de executar. Se for uma pasta nova, ela será criada. Isso também permite validar o programa sem tocar no histórico principal.

## Verificação

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe tools\verify_app.py --seconds 22
```

O primeiro comando cobre regras, alertas, ausência de sensores, persistência, exportações, cancelamento e proteção de processos. O segundo abre a interface fora da tela, consulta o hardware real, percorre todas as páginas, gera PDF/CSV/JSON, salva uma captura e verifica o encerramento. Artefatos ficam em `artifacts/verification_<timestamp>`. Use `--visible` para acompanhar na tela. Restrições de sandbox/WMI podem limitar as fontes na verificação.

Para executar também os quatro benchmarks reais, curtos e com limites de recurso, há um verificador **opcional**. Ele gera carga por alguns segundos, escreve até 512 MiB em arquivos temporários e pode baixar até 5 MB:

```powershell
.\.venv\Scripts\python.exe tools\verify_benchmarks.py
```

## Executável opcional

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\gerar_executavel.ps1
```

Saída: `dist\PC_CONTROL\PC_CONTROL.exe`. Distribua a pasta inteira, incluindo `_internal`; o formato de pasta evita extração temporária a cada abertura. O script baixa PyInstaller. O executável gerado localmente não é assinado; a geração é opcional e não faz parte da instalação Python padrão. Para distribuição comercial, revise as licenças de Qt/PySide6 e dependências e teste o pacote em uma máquina limpa.

## Referências de implementação

[Qt: threads e sinais](https://doc.qt.io/qtforpython-6/examples/example_widgets_thread_signals.html), [Qt: bandeja](https://doc.qt.io/qtforpython-6/PySide6/QtWidgets/QSystemTrayIcon.html), [PyQtGraph: séries e dados ausentes](https://pyqtgraph.readthedocs.io/en/latest/api_reference/graphicsItems/plotdataitem.html), [NVML: consultas de dispositivos](https://docs.nvidia.com/deploy/nvml-api/latest/api/group__nvmlDeviceQueries.html), [smartmontools](https://www.smartmontools.org/).
