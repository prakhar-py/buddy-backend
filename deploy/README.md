# EC2 operations

The Expo origin is `https://52.206.197.86`. [Health](https://52.206.197.86/health) is public. The API requires a Buddy token. Keep the existing public IP assigned to the instance. A change of address requires a new certificate and Expo configuration.

## Connect and copy the token

These examples use the deployment Mac. Run the commands from the repository root. Verify the host key on a new machine.

```sh
key="$HOME/Downloads/akshay-lenskart-pem.pem"
host=ubuntu@52.206.197.86
ssh -i "$key" "$host" 'sudo cat /var/lib/buddy/client.token' | pbcopy
```

Give the Expo developer the copied token separately. The client token is different from the SSH key and Groq key.

## Update this instance

Commit the code you want to deploy, then run `./scripts/deploy.sh "$key" "$host"`. It sends the committed backend, runs the Python tests in a separate release directory and checks OCR before switching the service. Expect a short restart. Update dependencies separately if requirements changed. This script targets the provisioned instance.

- Nginx listens on 443 and proxies to `127.0.0.1:8000`. Port 80 serves certificate validation. Allow inbound TCP 80 and 443 and keep port 22 available to operators.
- `buddy.service` runs one Python process as `buddy`. Its environment file is `/etc/buddy/buddy.env` (root only). Edit with `sudoedit` on the server and run `sudo systemctl restart buddy`. This deployment enables Groq and approved audio uploads. Optional live Lens needs `SERPAPI_API_KEY`. Scheduled review needs `NIGHTLY_SESSION`.
- The database, optional catalogue and token live under `/var/lib/buddy`. Deployments leave them in place. Binaries and releases live under `/opt/buddy`.
- Nginx config is installed from [nginx.conf](nginx.conf). The [renewal timer](buddy-renew.timer) checks twice a day. [Certbot's IP certificate instructions](https://letsencrypt.org/2026/03/11/shorter-certs-certbot) explain the short-lived certificate. This instance uses the Certbot virtual environment under `/opt/buddy/certbot` and TLS configuration under `/etc/buddy/tls`.
- The app deployment script changes only the release symlink. Nginx and systemd files in this folder are installed separately.

## Check the running service

```sh
curl -fsS https://52.206.197.86/health
ssh -i "$key" "$host" 'systemctl is-active buddy nginx buddy-renew.timer && readlink -f /opt/buddy/current'
ssh -i "$key" "$host" 'sudo journalctl -u buddy -n 30 --no-pager'
```
