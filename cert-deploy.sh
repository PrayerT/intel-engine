#!/usr/bin/env bash
# acme.sh reloadcmd:证书签发/续期后,把新证书重新绑定到两个 CDN 域名。
# 由 acme.sh --install-cert --reloadcmd 自动调用(首次 + 每次续期)。
# 依赖:/root/certs/{fullchain,key}.pem(acme install-cert 输出)+ aliyun CLI profile "acme"(受限 RAM AK)。
set -euo pipefail
PUB=$(cat /root/certs/fullchain.pem)
PRI=$(cat /root/certs/key.pem)
for D in intel.yisuitec.com intel-api.yisuitec.com; do
  ok=0
  for i in 1 2 3 4 5; do
    if aliyun cdn SetCdnDomainSSLCertificate --profile acme \
        --DomainName "$D" --SSLProtocol on --CertType upload \
        --CertName "${D//./-}-auto" "--SSLPub=$PUB" "--SSLPri=$PRI" >/dev/null 2>&1; then
      ok=1; break
    fi
    sleep 3
  done
  [ "$ok" = 1 ] && echo "  ✅ 已更新 $D 证书" || echo "  ⚠️ $D 证书更新失败(5 次重试)"
done
