# MediaMTX Real-time Dashboard

Real-time monitoring dashboard for MediaMTX streaming server with live bandwidth graphs and path analytics.

![Dashbaord](images/dashboard.png)

## Quick Start

```bash
pip install gradio requests pandas python-dateutil plotly
python mediamtx_dashboard.py
```

Dashboard: http://localhost:7860

## Configuration

### MediaMTX Setup
```yaml
# mediamtx.yml
api: yes
apiAddress: 127.0.0.1:9997
```

### Remote Access
Access server over SSH:
```bash
ssh -L 9997:localhost:9997 user@HOST
```
Then use `http://localhost:9997/v3/paths/list` in dashboard.

## Features

- Real-time bandwidth monitoring with interactive charts
- Auto-refresh (1-60 seconds, configurable)
- Path status tracking and reader analytics
- Modern white-mode UI with statistics cards
- Historical data visualization (25-minute retention)

## Troubleshooting

- Verify MediaMTX API is enabled on port 9997
- Use SSH port forwarding for remote servers
- Check firewall settings if connection fails