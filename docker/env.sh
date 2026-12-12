set -euo pipefail
cd "$(dirname "$0")/.."
touch .env
declare -A env
while IFS='=' read -r k v; do [[ $k =~ ^[A-Z_a-z0-9]+$ ]] && env[$k]=$v; done < .env
while IFS='=' read -r k v; do
  [[ $k =~ ^[A-Z_a-z0-9]+$ ]] || continue
  [[ -n ${env[$k]+x} ]] && continue
  case $v in
    '<generate>') v=$(openssl rand -hex 24) ;;
    '<generate-fernet>') v=$(openssl rand -base64 32 | tr '+/' '-_') ;;
  esac
  [[ $k == HOST_UID ]] && v=$(id -u)
  while [[ $v =~ \$\{([A-Za-z_0-9]+)\} ]]; do v=${v//"${BASH_REMATCH[0]}"/${env[${BASH_REMATCH[1]}]}}; done
  env[$k]=$v
  printf '%s=%s\n' "$k" "$v" >> .env
  echo "added $k"
done < .env.example
chmod 600 .env
