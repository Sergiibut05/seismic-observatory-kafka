$ErrorActionPreference = 'Stop'

$repositoryRoot = Split-Path -Parent $PSScriptRoot
$envPath = Join-Path $repositoryRoot '.env'
if (-not (Test-Path $envPath)) {
    throw 'No existe .env. Crea y configura primero el fichero siguiendo el README.'
}

$settings = @{}
foreach ($line in Get-Content -LiteralPath $envPath) {
    if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)=(.*)$') {
        $settings[$Matches[1]] = $Matches[2]
    }
}

$requiredSettings = @(
    'AWS_REGION',
    'AWS_BASTION_INSTANCE_ID',
    'AWS_BASTION_SECURITY_GROUP_ID',
    'AWS_BASTION_KEY_PATH',
    'AWS_BASTION_KNOWN_HOSTS'
)
foreach ($name in $requiredSettings) {
    if ([string]::IsNullOrWhiteSpace($settings[$name])) {
        throw "Falta $name en .env."
    }
}

$knownHostsPath = [Environment]::ExpandEnvironmentVariables($settings['AWS_BASTION_KNOWN_HOSTS'])
if (-not (Test-Path -LiteralPath $knownHostsPath -PathType Leaf)) {
    throw "No se encontró $knownHostsPath. Fija primero la huella del host verificada contra la salida de consola de EC2."
}

$aws = Get-Command aws -ErrorAction SilentlyContinue
if ($aws) {
    $awsPath = $aws.Source
} else {
    $awsPath = 'C:\Program Files\Amazon\AWSCLIV2\aws.exe'
    if (-not (Test-Path $awsPath)) {
        throw 'No se encontró AWS CLI. Abre una terminal nueva o reinstala AWS CLI.'
    }
}

$region = $settings['AWS_REGION']
$instanceId = $settings['AWS_BASTION_INSTANCE_ID']
$securityGroupId = $settings['AWS_BASTION_SECURITY_GROUP_ID']
$null = & $awsPath sts get-caller-identity --region $region --output text
if ($LASTEXITCODE -ne 0) {
    throw 'AWS CLI no tiene credenciales válidas. Renueva la sesión de AWS Academy y vuelve a intentarlo.'
}

$instanceJson = & $awsPath ec2 describe-instances --region $region --instance-ids $instanceId --output json
if ($LASTEXITCODE -ne 0) {
    throw "No se pudo consultar la instancia $instanceId."
}
$instance = ($instanceJson | ConvertFrom-Json).Reservations[0].Instances[0]
if (-not $instance) {
    throw "No se encontró la instancia $instanceId."
}

if ($instance.State.Name -eq 'stopped') {
    & $awsPath ec2 start-instances --region $region --instance-ids $instanceId | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "No se pudo iniciar $instanceId."
    }
}
if ($instance.State.Name -notin @('running', 'stopped', 'pending')) {
    throw "Estado de instancia no compatible: $($instance.State.Name)."
}

& $awsPath ec2 wait instance-running --region $region --instance-ids $instanceId
if ($LASTEXITCODE -ne 0) {
    throw "La instancia $instanceId no llegó al estado running."
}
& $awsPath ec2 wait instance-status-ok --region $region --instance-ids $instanceId
if ($LASTEXITCODE -ne 0) {
    throw "Las comprobaciones de salud de $instanceId no finalizaron correctamente."
}

$publicIp = (Invoke-RestMethod -Uri 'https://checkip.amazonaws.com' -TimeoutSec 15).Trim()
$cidr = "$publicIp/32"
$groupJson = & $awsPath ec2 describe-security-groups --region $region --group-ids $securityGroupId --output json
if ($LASTEXITCODE -ne 0) {
    throw "No se pudo consultar el grupo de seguridad $securityGroupId."
}
$group = ($groupJson | ConvertFrom-Json).SecurityGroups[0]
if (-not $group) {
    throw "No se encontró el grupo de seguridad $securityGroupId."
}

$allowedCidrs = @()
if (-not [string]::IsNullOrWhiteSpace($settings['AWS_BASTION_ALLOWED_CIDRS'])) {
    $allowedCidrs = @($settings['AWS_BASTION_ALLOWED_CIDRS'] -split '[,;]' | ForEach-Object { $_.Trim() } | Where-Object { $_ })
}
$allowedCidrs += $cidr
$allowedCidrs = @($allowedCidrs | Select-Object -Unique)
foreach ($allowedCidr in $allowedCidrs) {
    $address = $allowedCidr -replace '/32$', ''
    $parsedAddress = $null
    if ($allowedCidr -notmatch '^(\d{1,3}\.){3}\d{1,3}/32$' -or
        -not [System.Net.IPAddress]::TryParse($address, [ref]$parsedAddress) -or
        $parsedAddress.AddressFamily -ne [System.Net.Sockets.AddressFamily]::InterNetwork) {
        throw "Solo se admiten direcciones IPv4 individuales (/32) en AWS_BASTION_ALLOWED_CIDRS: $allowedCidr."
    }
}

$existingCidrs = @()
foreach ($permission in $group.IpPermissions) {
    if ($permission.IpProtocol -ne 'tcp' -or $permission.FromPort -ne 22 -or $permission.ToPort -ne 22 -or
        @($permission.Ipv6Ranges).Count -gt 0 -or @($permission.PrefixListIds).Count -gt 0 -or
        @($permission.UserIdGroupPairs).Count -gt 0) {
        throw 'El grupo de seguridad tiene una regla SSH inesperada; no se modificó.'
    }
    foreach ($range in $permission.IpRanges) {
        if ($range.CidrIp -notmatch '/32$') {
            throw 'El grupo de seguridad contiene una regla SSH que no está limitada a una sola IP.'
        }
        $existingCidrs += $range.CidrIp
    }
}

foreach ($oldCidr in $existingCidrs | Where-Object { $_ -notin $allowedCidrs }) {
    & $awsPath ec2 revoke-security-group-ingress --region $region --group-id $securityGroupId --protocol tcp --port 22 --cidr $oldCidr | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "No se pudo retirar la regla SSH obsoleta $oldCidr."
    }
}
foreach ($allowedCidr in $allowedCidrs | Where-Object { $_ -notin $existingCidrs }) {
    & $awsPath ec2 authorize-security-group-ingress --region $region --group-id $securityGroupId --protocol tcp --port 22 --cidr $allowedCidr | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "No se pudo limitar SSH a $allowedCidr."
    }
}

$instanceJson = & $awsPath ec2 describe-instances --region $region --instance-ids $instanceId --output json
if ($LASTEXITCODE -ne 0) {
    throw "No se pudo volver a consultar la instancia $instanceId."
}
$publicInstanceIp = ($instanceJson | ConvertFrom-Json).Reservations[0].Instances[0].PublicIpAddress
if ([string]::IsNullOrWhiteSpace($publicInstanceIp)) {
    throw 'La instancia no tiene una IP pública asignada.'
}

$lines = [System.Collections.Generic.List[string]]::new()
foreach ($line in [System.IO.File]::ReadAllLines($envPath)) {
    if ($line -notmatch '^AWS_BASTION_HOST=' -and $line -notmatch '^AWS_BASTION_ALLOWED_CIDRS=') {
        $lines.Add($line)
    }
}
$lines.Add("AWS_BASTION_HOST=$publicInstanceIp")
$lines.Add("AWS_BASTION_ALLOWED_CIDRS=$($allowedCidrs -join ';')")
[System.IO.File]::WriteAllLines($envPath, $lines, (New-Object System.Text.UTF8Encoding($false)))

Push-Location $repositoryRoot
try {
    & docker compose -f compose.yaml -f compose.aws.yaml up --build -d postgres-tunnel
    if ($LASTEXITCODE -ne 0) {
        throw 'No se pudo iniciar el túnel SSH. Revisa la clave, la huella fijada y docker compose logs postgres-tunnel.'
    }
} finally {
    Pop-Location
}

Write-Output "Túnel SSH configurado para $publicInstanceIp; SSH limitado a: $($allowedCidrs -join ', ')."
