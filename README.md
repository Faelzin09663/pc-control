<div align="center">

# PC CONTROL

**Seu computador, em perspectiva.**

Uma central desktop para acompanhar o desempenho, conhecer o hardware e consultar o histórico do seu PC.

**Python 3.12+ · PySide6 · Windows 10/11 · SQLite**

[Começar](#começar) · [Captura](#captura-de-tela) · [Arquitetura](#arquitetura) · [Guia técnico](docs/GUIA_TECNICO.md)

</div>

![PC CONTROL em execução no Windows, com métricas reais de CPU, GPU, memória e armazenamento](docs/screenshots/01-dashboard.jpg)

<p align="center"><sub>Captura real do aplicativo em execução. As leituras refletem o computador utilizado.</sub></p>

## O projeto

O **PC CONTROL** reúne monitoramento, inventário e diagnóstico em uma interface em português, com navegação lateral, cards, indicadores circulares e gráficos em tempo real.

A proposta é tornar os dados do computador fáceis de acompanhar, preservando a precisão das leituras. Métricas ao vivo são separadas do inventário estático; informações que o sistema não fornece aparecem como indisponíveis. A coleta acontece em segundo plano, e o histórico fica armazenado localmente.

## Principais recursos

| Área | O que você pode acompanhar |
| --- | --- |
| **Dashboard** | CPU, GPU, RAM, ocupação dos volumes, tráfego de rede, tempo ligado e processos ativos. |
| **CPU e GPU** | Utilização, frequência, memória de vídeo, driver, potência e sensores térmicos compatíveis. |
| **Memória e discos** | Consumo de RAM, módulos instalados, volumes, espaço disponível, atividade de E/S e consulta SMART. |
| **Rede e processos** | Adaptadores, taxas de download/upload, teste de latência, pesquisa e ordenação de processos. |
| **Inventário e temperaturas** | Placa-mãe, BIOS, dispositivos e sensores disponíveis, com limites térmicos configuráveis. |
| **Diagnóstico e alertas** | Observações por categoria, gravidade, possíveis causas, recomendações e notificações configuráveis. |
| **Benchmarks** | Testes opcionais de CPU, memória, disco e download, com cancelamento e resultados locais. |
| **Histórico e relatórios** | Comparação de períodos, picos de uso, temperaturas por sensor e exportação em PDF, CSV e JSON. |
| **Personalização** | Temas escuro/claro, cor de destaque, intervalo de coleta, °C/°F, gráficos, cards e bandeja do sistema. |

São **13 telas**, organizadas entre monitoramento, sistema e ferramentas.

## Captura de tela

A imagem de apresentação foi capturada diretamente da janela do aplicativo no Windows, com leituras reais de hardware e desempenho.

[Abrir dashboard em resolução original](docs/screenshots/01-dashboard.jpg) · [Material de apresentação para LinkedIn](social/linkedin)

## Começar

### Requisitos

- Windows 10 ou 11 de 64 bits.
- Python **3.12 ou superior**, com pip. O projeto foi validado com Python 3.13.
- Conexão com a internet para instalar as dependências.

### Instalação

Abra o PowerShell e execute:

```powershell
git clone https://github.com/Faelzin09663/pc-control.git
cd pc-control
powershell -NoProfile -ExecutionPolicy Bypass -File .\instalar.ps1
```

O instalador cria o ambiente virtual `.venv` e instala as dependências do projeto. A opção `ExecutionPolicy` vale somente para esse comando.

### Executar

Abra **[PC CONTROL.cmd](PC%20CONTROL.cmd)** com dois cliques ou execute:

```powershell
.\.venv\Scripts\python.exe -m pccontrol
```

<details>
<summary><strong>Instalação manual</strong></summary>

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pccontrol
```

Se `python` ou `py` abrir a Microsoft Store, use o caminho completo do Python instalado. O script fornecido procura instalações locais e evita esse alias.

</details>

Ao fechar a janela, o aplicativo pode continuar na bandeja, conforme a preferência salva. Para encerrar completamente, use **Sair** no menu da bandeja ou desative essa opção em Configurações.

## Tecnologias

| Tecnologia | Papel no projeto |
| --- | --- |
| **Python** | Lógica da aplicação e integração com o sistema operacional. |
| **PySide6 / Qt** | Interface, sinais, slots, threads e bandeja do sistema. |
| **psutil** | Métricas de CPU, memória, discos, rede e processos. |
| **PyQtGraph + NumPy** | Séries temporais e visualização dos dados. |
| **NVML** | Telemetria de GPUs NVIDIA pelo driver instalado. |
| **CIM/WMI e Windows API** | Inventário, memória comprometida, eventos e integrações do Windows. |
| **SQLite** | Histórico, alertas, inventário e resultados de testes. |
| **ReportLab** | Geração de relatórios PDF. |

## Arquitetura

```mermaid
flowchart LR
    A[psutil / NVML / CIM / sensores] --> B[Coleta em segundo plano]
    B --> C[Snapshot de métricas]
    C --> D[Interface PySide6]
    C --> E[Diagnóstico e alertas]
    E --> D
    C --> F[(SQLite local)]
    F --> G[Histórico e relatórios]
    G --> D
```

A thread principal cuida da interface. Workers independentes coletam métricas rápidas, sensores e processos. Inventário, SMART, eventos, testes de conexão e relatórios usam tarefas de segundo plano. O benchmark de CPU utiliza processos Python separados.

```text
pc-control/
├── pccontrol/
│   ├── ui/                # Telas, componentes visuais e temas
│   ├── collectors/        # Integrações de hardware e sistema
│   ├── workers.py         # Coleta e tarefas em segundo plano
│   ├── diagnostics.py     # Regras de diagnóstico e alertas
│   ├── storage.py         # Persistência e consultas SQLite
│   ├── reports.py         # PDF, CSV e JSON
│   ├── benchmarks.py      # Testes de desempenho
│   └── config.py          # Preferências e inicialização
├── docs/                  # Guia técnico e capturas reais
├── social/linkedin/       # Material de apresentação
├── tests/                 # Testes automatizados
└── tools/                 # Verificadores de integração
```

## Disponibilidade dos sensores

As informações disponíveis dependem do hardware, do driver e das permissões fornecidas pelo Windows.

| Fonte | Disponibilidade |
| --- | --- |
| **Métricas gerais** | psutil e APIs do Windows; contadores desativados são tratados individualmente. |
| **GPU NVIDIA** | NVML, quando o driver e o modelo suportam a leitura. |
| **Temperaturas adicionais e GPUs AMD/Intel** | Telemetria complementar por LibreHardwareMonitor/OpenHardwareMonitor com WMI acessível. |
| **Saúde e atributos SMART** | Consulta opcional com `smartctl`, do smartmontools. Algumas controladoras exigem permissões adicionais. |

`—` ou **Não disponível** indicam ausência de leitura. O diagnóstico informa sua cobertura e descreve possíveis causas, sem tratar dados insuficientes como certeza. Versões de drivers são inventariadas; a existência de atualizações não é afirmada sem uma fonte oficial.

Consulte o [guia técnico](docs/GUIA_TECNICO.md#fontes-de-dados-e-limites-reais) para conhecer as fontes, unidades, limitações e configuração dos provedores opcionais.

## Histórico e privacidade

- Os dados ficam em `%LOCALAPPDATA%\PC CONTROL`.
- As amostras são gravadas a cada **5 segundos**; a retenção padrão é de **30 dias**, configurável.
- O aplicativo não envia telemetria. Conexões externas são iniciadas nos testes de rede solicitados pelo usuário.
- Encerramento de processos exige confirmação; benchmarks são opcionais e canceláveis.
- Os formatos e o conteúdo exportado estão descritos no [guia técnico](docs/GUIA_TECNICO.md#dados-privacidade-e-relatórios).

## Verificação

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

A suíte possui **14 testes** que cobrem persistência, regras de diagnóstico, alertas, exportações, sensores ausentes, cancelamento e proteção na identificação de processos.

Para percorrer as telas com coleta real, gerar exportações e verificar o encerramento dos workers:

```powershell
.\.venv\Scripts\python.exe tools\verify_app.py --seconds 22
```

Os testes reais de desempenho possuem um verificador separado e opcional. Consulte as [instruções de verificação](docs/GUIA_TECNICO.md#verificação) antes de executá-lo.

## Gerar executável

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\gerar_executavel.ps1
```

O script utiliza PyInstaller. A saída fica em `dist\PC_CONTROL\PC_CONTROL.exe`; distribua a pasta completa. O empacotamento é opcional e separado da execução em Python.

## Documentação e contribuição

- [Guia técnico completo](docs/GUIA_TECNICO.md): funcionamento, fontes, sensores, testes, exportações e configurações.
- [Material de apresentação](social/linkedin/README.md): captura e texto para LinkedIn.
- [Issues](https://github.com/Faelzin09663/pc-control/issues): problemas reproduzíveis e sugestões de melhoria.

Para reportar um problema, informe a versão do Windows, a versão do Python, os passos para reproduzir e a fonte de dados afetada. Remova identificadores pessoais de logs ou inventários antes de compartilhá-los.

---

Desenvolvido por [Rafael Geovane Lopes Bie](https://github.com/Faelzin09663).
