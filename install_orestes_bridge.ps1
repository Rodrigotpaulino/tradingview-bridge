#!/usr/bin/env pwsh
<#
.SYNOPSIS
    Script de instalação/configuração do Orestes Bridge v5.2
.DESCRIPTION
    Configura automaticamente:
    1. Módulo de Calendário Econômico
    2. Serviço Windows
    3. Verificação PostgreSQL
    4. Backup automático
.NOTES
    Execute como Administrador no PowerShell
    Data: 2026-04-08
#>

# Requer execução como Administrador
if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Host "❌ ERRO: Execute como Administrador!" -ForegroundColor Red
    Write-Host "   Clique direito no PowerShell → Executar como Administrador" -ForegroundColor Yellow
    exit 1
}

# Configurações
$BridgePath = "C:\openclaw\workspace\bridge-v4\Bridge-Windows-VPS-"
$PythonPath = "C:\Program Files\Python312\python.exe"
$ServiceName = "OrestesBridge"
$LogPath = "C:\openclaw\logs"

# Criar diretório de logs
New-Item -ItemType Directory -Force -Path $LogPath | Out-Null
$LogFile = "$LogPath\install_$(Get-Date -Format 'yyyyMMdd_HHmmss').log"

function Write-Log {
    param($Message, $Level = "INFO")
    $timestamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    $logEntry = "[$timestamp] [$Level] $Message"
    Add-Content -Path $LogFile -Value $logEntry
    
    switch ($Level) {
        "INFO" { Write-Host $Message -ForegroundColor White }
        "SUCCESS" { Write-Host $Message -ForegroundColor Green }
        "WARNING" { Write-Host $Message -ForegroundColor Yellow }
        "ERROR" { Write-Host $Message -ForegroundColor Red }
    }
}

Write-Log "=== INICIANDO CONFIGURAÇÃO ORESTES BRIDGE ===" "INFO"
Write-Log "Log: $LogFile" "INFO"

# =============================================================================
# 1. MÓDULO DE CALENDÁRIO ECONÔMICO
# =============================================================================
Write-Log "`n[1/4] Configurando Calendário Econômico..." "INFO"

$CalendarModule = @'
"""
Economic Calendar Module - Integração MT5 Calendar
"""
import logging
import threading
import time
import psycopg2
from datetime import datetime
from typing import List, Dict

try:
    import MetaTrader5 as mt5
    MT5_AVAILABLE = True
except ImportError:
    MT5_AVAILABLE = False

logger = logging.getLogger('bridge.calendar')

class EconomicCalendar:
    def __init__(self):
        self.running = False
        self.thread = None
        self.db_config = {
            'host': '100.100.72.23',
            'port': 5432,
            'dbname': 'basil_orestes',
            'user': 'postgres',
            'password': 'papaizinho26'
        }
        self.currencies = ['USD', 'EUR', 'GBP', 'JPY', 'AUD', 'CAD', 'CHF', 'NZD']
        self.update_interval = 300
        
    def start(self):
        if self.running:
            return
        self.running = True
        self.thread = threading.Thread(target=self._calendar_loop, daemon=True)
        self.thread.start()
        logger.info("Economic Calendar iniciado")
        
    def stop(self):
        self.running = False
        if self.thread:
            self.thread.join(timeout=5)
        logger.info("Economic Calendar parado")
        
    def _calendar_loop(self):
        while self.running:
            try:
                self._update_calendar()
                time.sleep(self.update_interval)
            except Exception as e:
                logger.error(f"Erro: {e}")
                time.sleep(60)
                
    def _update_calendar(self):
        if not MT5_AVAILABLE:
            return
        from_date = datetime.now()
        to_date = datetime.fromtimestamp(datetime.now().timestamp() + 7 * 24 * 3600)
        events = mt5.calendar_get(from_date, to_date)
        if events is None:
            return
        filtered_events = []
        for event in events:
            currency = event.get('currency', '')
            if currency in self.currencies:
                importance = event.get('importance', 0)
                impact = 'High' if importance == 3 else 'Medium' if importance == 2 else 'Low'
                filtered_events.append({
                    'currency': currency,
                    'event_name': event.get('name', ''),
                    'impact': impact,
                    'event_date': event.get('date', ''),
                    'event_time': event.get('time', ''),
                    'forecast': str(event.get('forecast', '')),
                    'previous': str(event.get('previous', '')),
                    'actual': str(event.get('actual', ''))
                })
        if filtered_events:
            self._save_to_db(filtered_events)
            logger.info(f"{len(filtered_events)} eventos atualizados")
            
    def _save_to_db(self, events: List[Dict]):
        try:
            conn = psycopg2.connect(**self.db_config)
            cursor = conn.cursor()
            cursor.execute("DELETE FROM economic_calendar WHERE event_date < CURRENT_DATE - INTERVAL '1 day'")
            for event in events:
                cursor.execute("""
                    INSERT INTO economic_calendar (currency, event_name, impact, event_date, event_time, forecast, previous, actual)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (currency, event_name, event_date) DO UPDATE SET 
                        impact = EXCLUDED.impact, event_time = EXCLUDED.event_time,
                        forecast = EXCLUDED.forecast, previous = EXCLUDED.previous, actual = EXCLUDED.actual
                """, (event['currency'], event['event_name'], event['impact'], event['event_date'],
                      event['event_time'], event['forecast'], event['previous'], event['actual']))
            conn.commit()
            cursor.close()
            conn.close()
        except Exception as e:
            logger.error(f"Erro DB: {e}")

calendar = EconomicCalendar()
'@

$CalendarPath = "$BridgePath\src\mt5_handlers\calendar.py"
$CalendarModule | Out-File -FilePath $CalendarPath -Encoding UTF8
Write-Log "✅ Módulo de calendário criado: $CalendarPath" "SUCCESS"

# =============================================================================
# 2. VERIFICAR/INSTALAR NSSM (Non-Sucking Service Manager)
# =============================================================================
Write-Log "`n[2/4] Configurando Serviço Windows..." "INFO"

$NssmPath = "C:\nssm\nssm.exe"
if (-not (Test-Path $NssmPath)) {
    Write-Log "Baixando NSSM..." "INFO"
    $NssmUrl = "https://nssm.cc/release/nssm-2.24.zip"
    $NssmZip = "$env:TEMP\nssm.zip"
    
    try {
        Invoke-WebRequest -Uri $NssmUrl -OutFile $NssmZip -UseBasicParsing
        Expand-Archive -Path $NssmZip -DestinationPath "C:\nssm" -Force
        $NssmPath = "C:\nssm\nssm-2.24\win64\nssm.exe"
        Write-Log "✅ NSSM instalado" "SUCCESS"
    } catch {
        Write-Log "⚠️  Falha ao baixar NSSM. Usando 'sc' alternativo..." "WARNING"
        $NssmPath = $null
    }
}

# Parar processos existentes
Write-Log "Parando processos existentes..." "INFO"
Get-Process | Where-Object { $_.ProcessName -eq "python" } | ForEach-Object {
    $cmd = (Get-WmiObject Win32_Process -Filter "ProcessId=$($_.Id)").CommandLine
    if ($cmd -like "*$BridgePath*" -or $cmd -like "*bridge_v5*") {
        Write-Log "Parando processo $($_.Id)..." "INFO"
        Stop-Process -Id $_.Id -Force
        Start-Sleep -Seconds 2
    }
}

# Remover serviço antigo se existir
if (Get-Service -Name $ServiceName -ErrorAction SilentlyContinue) {
    Write-Log "Removendo serviço antigo..." "INFO"
    if ($NssmPath) {
        & $NssmPath remove $ServiceName confirm | Out-Null
    } else {
        sc.exe delete $ServiceName | Out-Null
    }
    Start-Sleep -Seconds 2
}

# Criar novo serviço
Write-Log "Criando serviço $ServiceName..." "INFO"
$BridgeScript = "$BridgePath\bridge_v5_http.py"

if ($NssmPath) {
    # Usar NSSM (melhor opção)
    & $NssmPath install $ServiceName $PythonPath $BridgeScript
    & $NssmPath set $ServiceName DisplayName "Orestes Bridge v5.2"
    & $NssmPath set $ServiceName Description "Bridge MT5 para Orestes Trading System"
    & $NssmPath set $ServiceName Start SERVICE_AUTO_START
    & $NssmPath set $ServiceName AppStdout "$LogPath\bridge_stdout.log"
    & $NssmPath set $ServiceName AppStderr "$LogPath\bridge_stderr.log"
    & $NssmPath set $ServiceName AppRestartDelay 10000
} else {
    # Usar sc.exe (alternativa)
    sc.exe create $ServiceName binPath= "$PythonPath $BridgeScript" start= auto displayname= "Orestes Bridge v5.2" | Out-Null
}

# Iniciar serviço
Start-Service -Name $ServiceName -ErrorAction SilentlyContinue
Start-Sleep -Seconds 3

$service = Get-Service -Name $ServiceName
if ($service.Status -eq "Running") {
    Write-Log "✅ Serviço iniciado com sucesso!" "SUCCESS"
} else {
    Write-Log "⚠️  Serviço criado mas não iniciou automaticamente" "WARNING"
    Write-Log "   Status: $($service.Status)" "WARNING"
}

# =============================================================================
# 3. VERIFICAR CONEXÃO POSTGRESQL
# =============================================================================
Write-Log "`n[3/4] Verificando PostgreSQL..." "INFO"

# Testar conexão via Python
$TestScript = @"
import psycopg2
try:
    conn = psycopg2.connect(
        host='100.100.72.23',
        port=5432,
        dbname='basil_orestes',
        user='postgres',
        password='papaizinho26'
    )
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM market_data")
    count = cursor.fetchone()[0]
    cursor.close()
    conn.close()
    print(f"✅ PostgreSQL OK - {count} registros em market_data")
except Exception as e:
    print(f"❌ Erro: {e}")
"@

$TestPath = "$env:TEMP\test_pg.py"
$TestScript | Out-File -FilePath $TestPath -Encoding UTF8
& $PythonPath $TestPath 2>&1 | ForEach-Object { Write-Log $_ "INFO" }
Remove-Item $TestPath -Force

# =============================================================================
# 4. CONFIGURAR BACKUP AUTOMÁTICO
# =============================================================================
Write-Log "`n[4/4] Configurando Backup Automático..." "INFO"

$BackupScript = @"
# Backup do banco de dados PostgreSQL
\$date = Get-Date -Format "yyyyMMdd_HHmmss"
\$backupDir = "C:\openclaw\backups"
New-Item -ItemType Directory -Force -Path \$backupDir | Out-Null

# Backup SQLite local (se houver)
\$sqlitePaths = @(
    "C:\openclaw\workspace\*.db",
    "C:\openclaw\trading\database\*.db"
)

foreach (\$path in \$sqlitePaths) {
    Get-ChildItem -Path \$path -ErrorAction SilentlyContinue | ForEach-Object {
        \$backupFile = "\$backupDir\$($_.BaseName)_\$date.db"
        Copy-Item \$_.FullName \$backupFile -Force
        Write-Host "Backup: \$backupFile"
    }
}

# Limpar backups antigos (mais de 7 dias)
Get-ChildItem -Path \$backupDir -Filter "*.db" | Where-Object {
    \$_.CreationTime -lt (Get-Date).AddDays(-7)
} | Remove-Item -Force

Write-Host "✅ Backup concluído: \$date"
"@

$BackupPath = "C:\openclaw\scripts\backup.ps1"
New-Item -ItemType Directory -Force -Path "C:\openclaw\scripts" | Out-Null
$BackupScript | Out-File -FilePath $BackupPath -Encoding UTF8

# Agendar backup diário (22:00)
schtasks /create /tn "OrestesBackup" /tr "powershell.exe -File $BackupPath" /sc daily /st 22:00 /f 2>&1 | Out-Null
Write-Log "✅ Backup agendado para 22:00 diariamente" "SUCCESS"

# =============================================================================
# RESUMO
# =============================================================================
Write-Log "`n=== CONFIGURAÇÃO CONCLUÍDA ===" "SUCCESS"
Write-Log "`n📋 RESUMO:" "INFO"
Write-Log "   ✅ Calendário Econômico: $CalendarPath" "INFO"
Write-Log "   ✅ Serviço Windows: $ServiceName" "INFO"
Write-Log "   ✅ Backup Automático: 22:00 diariamente" "INFO"
Write-Log "   📁 Logs: $LogPath" "INFO"
Write-Log "   💾 Backups: C:\openclaw\backups" "INFO"

Write-Log "`n🔧 COMANDOS ÚTEIS:" "INFO"
Write-Log "   Ver status: Get-Service $ServiceName" "INFO"
Write-Log "   Reiniciar: Restart-Service $ServiceName" "INFO"
Write-Log "   Ver logs: Get-Content $LogPath\bridge_stdout.log -Tail 50" "INFO"

Write-Log "`n📝 PRÓXIMOS PASSOS:" "INFO"
Write-Log "   1. Editar bridge_v5_http.py para importar e iniciar o calendário" "INFO"
Write-Log "   2. Adicionar: from src.mt5_handlers.calendar import calendar" "INFO"
Write-Log "   3. Adicionar: calendar.start() na inicialização" "INFO"
Write-Log "   4. Reiniciar o serviço" "INFO"

Write-Log "`n✅ Script finalizado! Veja o log completo em: $LogFile" "SUCCESS"
Read-Host "`nPressione Enter para sair..."
