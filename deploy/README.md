# EC2 operations

The Expo origin is `https://52.206.197.86`. [Health](https://52.206.197.86/health) is public. The live demo uses `BUDDY_PUBLIC_DEMO=1`. It accepts requests without a token. The default local server still requires one. Keep the existing public IP assigned to the instance. A change of address requires a new certificate and Expo configuration.

## Connect

These examples use the deployment Mac. Run the commands from the repository root. Verify the host key on a new machine.

```sh
key="$HOME/Downloads/akshay-lenskart-pem.pem"
host=ubuntu@52.206.197.86
ssh -i "$key" "$host" 'systemctl is-active buddy'
```

The public server stores demo chips and usage in `/var/lib/buddy/public-demo`. Anyone who knows a session ID can read and change its server data. Public calls can use the paid providers. To return to private mode, set `BUDDY_PUBLIC_DEMO=0`, set a new `BUDDY_TOKEN` in `/etc/buddy/buddy.env` and restart Buddy.

## Update this instance

Commit the code you want to deploy, then run `./scripts/deploy.sh "$key" "$host"`. It sends the committed backend, runs the Python tests in a separate release directory and checks OCR before switching the service. Expect a short restart. Update dependencies separately if requirements changed. This script targets the provisioned instance.

- Nginx listens on 443 and proxies to `127.0.0.1:8000`. Port 80 serves certificate validation. Allow inbound TCP 80 and 443 and keep port 22 available to operators.
- `buddy.service` runs one Python process as `buddy`. Its environment file is `/etc/buddy/buddy.env` (root only). Edit with `sudoedit` on the server and run `sudo systemctl restart buddy`. This deployment uses `GROQ_MODEL=openai/gpt-oss-120b` for reasoning and enables approved audio uploads. Optional live Lens needs `SERPAPI_API_KEY`. Scheduled review needs `NIGHTLY_SESSION`.
- The database, optional catalogue and token live under `/var/lib/buddy`. Deployments leave them in place. Binaries and releases live under `/opt/buddy`.
- Nginx config is installed from [nginx.conf](nginx.conf). The [renewal timer](buddy-renew.timer) checks twice a day. [Certbot's IP certificate instructions](https://letsencrypt.org/2026/03/11/shorter-certs-certbot) explain the short-lived certificate. This instance uses the Certbot virtual environment under `/opt/buddy/certbot` and TLS configuration under `/etc/buddy/tls`.
- The app deployment script changes only the release symlink. Nginx and systemd files in this folder are installed separately.

## Speech model

The live service uses `BUDDY_TTS_DIR=/opt/buddy/voice/s3` in the restricted environment file. Model weights stay outside the releases. On a new host, follow the [model setup](../README.md#optional-server-speech) with the service virtual environment. Ensure the service user can read the files. The API warms its voice during startup.

## Check the running service

```sh
curl -fsS https://52.206.197.86/health
ssh -i "$key" "$host" 'systemctl is-active buddy nginx buddy-renew.timer && readlink -f /opt/buddy/current'
ssh -i "$key" "$host" 'sudo journalctl -u buddy -n 30 --no-pager'
```
