# mediamtx_dashboard.py
# Enhanced Gradio dashboard for MediaMTX with real-time monitoring graphs
# pip install gradio requests pandas python-dateutil plotly

import requests
import gradio as gr
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
from plotly.subplots import make_subplots
from datetime import datetime, timezone, timedelta
from dateutil import parser as dtparser
from typing import List, Dict, Any
import json
import time
from collections import defaultdict, deque

# Global storage for time-series data (in production, consider using Redis or a database)
historical_data = defaultdict(lambda: {
    'timestamps': deque(maxlen=300),  # Keep last 300 data points (25 minutes at 5s intervals)
    'bytes_received': deque(maxlen=300),
    'bytes_sent': deque(maxlen=300),
    'readers_count': deque(maxlen=300),
    'ready_status': deque(maxlen=300)
})

def human_bytes(n: int) -> str:
    if n is None:
        return "0 B"
    units = ["B", "KB", "MB", "GB", "TB"]
    i = 0
    f = float(n)
    while f >= 1024 and i < len(units) - 1:
        f /= 1024.0
        i += 1
    return f"{f:.2f} {units[i]}"

def since(iso: str) -> str:
    try:
        t = dtparser.isoparse(iso)
        now = datetime.now(timezone.utc)
        delta = now - t
        s = int(delta.total_seconds())
        d, r = divmod(s, 86400)
        h, r = divmod(r, 3600)
        m, _ = divmod(r, 60)
        parts = []
        if d: parts.append(f"{d}d")
        if h: parts.append(f"{h}h")
        if m: parts.append(f"{m}m")
        if not parts: parts.append(f"{s}s")
        return " ".join(parts)
    except Exception:
        return "-"

def fetch_paths(api_url: str) -> Dict[str, Any]:
    try:
        r = requests.get(api_url, timeout=10)
        if r.status_code != 200:
            return {"error": f"HTTP {r.status_code}: {r.text[:200]}"}
        data = r.json()
        items = data.get("items", [])
        
        # Store historical data
        timestamp = datetime.now()
        for item in items:
            path_name = item.get("name", "unknown")
            historical_data[path_name]['timestamps'].append(timestamp)
            historical_data[path_name]['bytes_received'].append(item.get("bytesReceived", 0) or 0)
            historical_data[path_name]['bytes_sent'].append(item.get("bytesSent", 0) or 0)
            historical_data[path_name]['readers_count'].append(len(item.get("readers", []) or []))
            historical_data[path_name]['ready_status'].append(1 if item.get("ready") else 0)
        
        return {"raw": items, "timestamp": timestamp.strftime("%Y-%m-%d %H:%M:%S")}
    except Exception as e:
        return {"error": str(e)}

def build_table(items: List[Dict[str, Any]]) -> pd.DataFrame:
    rows = []
    for it in items:
        readers = it.get("readers", []) or []
        reader_types = [r.get("type", "-") for r in readers]
        
        # Calculate rates if we have historical data
        path_name = it.get("name", "-")
        rate_in = rate_out = "-"
        if path_name in historical_data and len(historical_data[path_name]['bytes_received']) >= 2:
            recent_bytes = list(historical_data[path_name]['bytes_received'])
            recent_times = list(historical_data[path_name]['timestamps'])
            if len(recent_bytes) >= 2:
                time_diff = (recent_times[-1] - recent_times[-2]).total_seconds()
                if time_diff > 0:
                    bytes_diff_in = recent_bytes[-1] - recent_bytes[-2]
                    bytes_diff_out = list(historical_data[path_name]['bytes_sent'])[-1] - list(historical_data[path_name]['bytes_sent'])[-2]
                    rate_in = f"{human_bytes(bytes_diff_in/time_diff)}/s"
                    rate_out = f"{human_bytes(bytes_diff_out/time_diff)}/s"
        
        rows.append({
            "Path": path_name,
            "Ready": "✅ Yes" if it.get("ready") else "❌ No",
            "Up Time": since(it.get("readyTime", "")),
            "Tracks": ", ".join(it.get("tracks", [])) or "-",
            "Total In": human_bytes(it.get("bytesReceived")),
            "Total Out": human_bytes(it.get("bytesSent")),
            "Rate In": rate_in,
            "Rate Out": rate_out,
            "Readers": len(readers),
            "Types": ", ".join(reader_types) or "-",
            "Source": (it.get("source") or {}).get("type", "-"),
        })
    df = pd.DataFrame(rows)
    if not df.empty:
        df = df.sort_values(by=["Path"]).reset_index(drop=True)
    return df

def build_cards(items: List[Dict[str, Any]], last_update: str) -> str:
    total_paths = len(items)
    ready_paths = sum(1 for it in items if it.get("ready"))
    total_readers = sum(len(it.get("readers", []) or []) for it in items)
    total_bytes_in = sum(it.get("bytesReceived", 0) or 0 for it in items)
    total_bytes_out = sum(it.get("bytesSent", 0) or 0 for it in items)
    
    parts = [
        f"""
        <style>
        .overview{{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:16px;margin-bottom:20px}}
        .stat-card{{color:white;padding:20px;border-radius:12px;text-align:center;box-shadow:0 4px 6px rgba(0,0,0,0.1)}}
        .stat-value{{font-size:28px;font-weight:bold;margin-bottom:5px}}
        .stat-label{{font-size:14px;opacity:1}}
        .update-info{{text-align:center;margin-bottom:15px;color:#666;font-size:13px}}
        .cards{{display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:12px}}
        .card{{border:1px solid #e5e7eb;border-radius:14px;padding:14px;background:#fff;box-shadow:0 2px 4px rgba(0,0,0,.06);transition:transform 0.2s,box-shadow 0.2s}}
        .card:hover{{transform:translateY(-2px);box-shadow:0 4px 8px rgba(0,0,0,.12)}}
        .head{{display:flex;justify-content:space-between;align-items:center;margin-bottom:8px}}
        .name{{font-weight:600;font-size:15px;color:#1f2937}}
        .pill{{padding:3px 10px;border-radius:999px;font-size:11px;font-weight:600}}
        .ok{{background:#d1fae5;color:#065f46;border:1px solid #10b981}}
        .no{{background:#fee2e2;color:#991b1b;border:1px solid #ef4444}}
        .kv{{display:grid;grid-template-columns:100px 1fr;gap:8px;font-size:13px;margin-top:6px}}
        .k{{color:#6b7280;font-weight:500}}
        .v{{color:#111827;word-break:break-all;font-weight:400}}
        .sub{{color:#374151;font-size:12px;margin-top:10px;font-weight:500}}
        .chip{{display:inline-block;margin:2px 4px 2px 0;padding:3px 8px;border-radius:999px;border:1px solid #d1d5db;background:#f3f4f6;font-size:11px;color:#374151}}
        </style>
        <div class="update-info">Last updated: {last_update}</div>
        <div class="overview">
          <div class="stat-card">
            <div class="stat-value">{total_paths}</div>
            <div class="stat-label">Total Paths</div>
          </div>
          <div class="stat-card">
            <div class="stat-value">{ready_paths}</div>
            <div class="stat-label">Ready Paths</div>
          </div>
          <div class="stat-card">
            <div class="stat-value">{total_readers}</div>
            <div class="stat-label">Active Readers</div>
          </div>
          <div class="stat-card">
            <div class="stat-value">{human_bytes(total_bytes_in)}</div>
            <div class="stat-label">Total Bytes In</div>
          </div>
          <div class="stat-card">
            <div class="stat-value">{human_bytes(total_bytes_out)}</div>
            <div class="stat-label">Total Bytes Out</div>
          </div>
        </div>
        <div class="cards">
        """
    ]
    
    for it in items:
        readers = it.get("readers", []) or []
        reader_types = [r.get("type", "-") for r in readers]
        parts.append(f"""
        <div class="card">
          <div class="head">
            <div class="name">{it.get('name','-')}</div>
            <div class="pill {'ok' if it.get('ready') else 'no'}">{'READY' if it.get('ready') else 'NOT READY'}</div>
          </div>
          <div class="kv"><div class="k">Up Time</div><div class="v">{since(it.get('readyTime',''))}</div></div>
          <div class="kv"><div class="k">Tracks</div><div class="v">{', '.join(it.get('tracks',[])) or '-'}</div></div>
          <div class="kv"><div class="k">Source</div><div class="v">{(it.get('source') or {}).get('type','-')}</div></div>
          <div class="kv"><div class="k">Bytes In</div><div class="v">{human_bytes(it.get('bytesReceived'))}</div></div>
          <div class="kv"><div class="k">Bytes Out</div><div class="v">{human_bytes(it.get('bytesSent'))}</div></div>
          <div class="sub">Readers ({len(readers)}):</div>
          <div>
            {''.join(f'<span class="chip">{rt}</span>' for rt in reader_types) or '<span class="chip">-</span>'}
          </div>
        </div>
        """)
    parts.append("</div>")
    return "\n".join(parts)

def create_bandwidth_chart() -> go.Figure:
    """Create real-time bandwidth monitoring chart"""
    fig = make_subplots(
        rows=2, cols=1,
        subplot_titles=('Bandwidth Usage', 'Reader Count'),
        vertical_spacing=0.1,
        specs=[[{"secondary_y": False}], [{"secondary_y": False}]]
    )
    
    colors = px.colors.qualitative.Set3
    color_idx = 0
    
    for path_name, data in historical_data.items():
        if len(data['timestamps']) < 2:
            continue
            
        timestamps = list(data['timestamps'])
        bytes_in = list(data['bytes_received'])
        bytes_out = list(data['bytes_sent'])
        readers = list(data['readers_count'])
        
        # Calculate bandwidth rates
        rates_in = []
        rates_out = []
        rate_timestamps = []
        
        for i in range(1, len(timestamps)):
            time_diff = (timestamps[i] - timestamps[i-1]).total_seconds()
            if time_diff > 0:
                rate_in = (bytes_in[i] - bytes_in[i-1]) / time_diff
                rate_out = (bytes_out[i] - bytes_out[i-1]) / time_diff
                rates_in.append(rate_in)
                rates_out.append(rate_out)
                rate_timestamps.append(timestamps[i])
        
        if not rate_timestamps:
            continue
            
        color = colors[color_idx % len(colors)]
        
        # Bandwidth chart
        fig.add_trace(
            go.Scatter(
                x=rate_timestamps, y=rates_in,
                name=f"{path_name} In",
                line=dict(color=color, width=2),
                hovertemplate=f"{path_name} In<br>%{{y:.2f}} B/s<br>%{{x}}<extra></extra>"
            ),
            row=1, col=1
        )
        
        fig.add_trace(
            go.Scatter(
                x=rate_timestamps, y=rates_out,
                name=f"{path_name} Out",
                line=dict(color=color, width=2, dash='dash'),
                hovertemplate=f"{path_name} Out<br>%{{y:.2f}} B/s<br>%{{x}}<extra></extra>"
            ),
            row=1, col=1
        )
        
        # Reader count chart
        fig.add_trace(
            go.Scatter(
                x=timestamps, y=readers,
                name=f"{path_name} Readers",
                line=dict(color=color, width=2),
                hovertemplate=f"{path_name}<br>Readers: %{{y}}<br>%{{x}}<extra></extra>",
                showlegend=False
            ),
            row=2, col=1
        )
        
        color_idx += 1
    
    fig.update_layout(
        height=600,
        title_text="Real-time MediaMTX Monitoring",
        title_x=0.5,
        showlegend=True,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        margin=dict(t=80, b=40, l=60, r=40)
    )
    
    fig.update_xaxes(title_text="Time", row=2, col=1)
    fig.update_yaxes(title_text="Bytes/second", row=1, col=1)
    fig.update_yaxes(title_text="Reader Count", row=2, col=1)
    
    return fig

def create_status_chart() -> go.Figure:
    """Create path status overview chart"""
    if not historical_data:
        return go.Figure().add_annotation(text="No data available", xref="paper", yref="paper", x=0.5, y=0.5, showarrow=False)
    
    fig = go.Figure()
    
    colors = px.colors.qualitative.Set3
    color_idx = 0
    
    for path_name, data in historical_data.items():
        if len(data['timestamps']) == 0:
            continue
            
        timestamps = list(data['timestamps'])
        status = list(data['ready_status'])
        
        color = colors[color_idx % len(colors)]
        
        fig.add_trace(
            go.Scatter(
                x=timestamps, y=status,
                name=path_name,
                mode='lines+markers',
                line=dict(color=color, width=3),
                marker=dict(size=6),
                hovertemplate=f"{path_name}<br>Status: %{{y}}<br>%{{x}}<extra></extra>"
            )
        )
        color_idx += 1
    
    fig.update_layout(
        title="Path Status Over Time",
        title_x=0.5,
        xaxis_title="Time",
        yaxis_title="Status (1=Ready, 0=Not Ready)",
        height=300,
        showlegend=True,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        margin=dict(t=60, b=40, l=60, r=40)
    )
    
    fig.update_yaxes(range=[-0.1, 1.1], tickmode='array', tickvals=[0, 1], ticktext=['Not Ready', 'Ready'])
    
    return fig

def paths_list(api_url: str):
    res = fetch_paths(api_url)
    if "error" in res:
        return (
            gr.update(value=f"❌ Error: {res['error']}"), 
            None, 
            gr.update(choices=[], value=None),
            go.Figure().add_annotation(text=f"Error: {res['error']}", xref="paper", yref="paper", x=0.5, y=0.5, showarrow=False),
            go.Figure().add_annotation(text="No data", xref="paper", yref="paper", x=0.5, y=0.5, showarrow=False)
        )
    
    items = res["raw"]
    timestamp = res["timestamp"]
    cards = build_cards(items, timestamp)
    table = build_table(items)
    choices = [it.get("name", "-") for it in items]
    
    # Create charts
    bandwidth_chart = create_bandwidth_chart()
    status_chart = create_status_chart()
    
    return (
        cards, 
        table, 
        gr.update(choices=choices, value=(choices[0] if choices else None)),
        bandwidth_chart,
        status_chart
    )

def path_details(api_url: str, path_name: str) -> str:
    if not path_name:
        return "<div style='text-align:center;color:#666;padding:20px'>Select a path to view details</div>"
    
    res = fetch_paths(api_url)
    if "error" in res:
        return f"<div style='color:#dc2626;padding:20px'>❌ {res['error']}</div>"
    
    items = res["raw"]
    it = next((x for x in items if x.get("name") == path_name), None)
    if not it:
        return "<div style='color:#dc2626;padding:20px'>Path not found.</div>"
    
    src = it.get("source") or {}
    readers = it.get("readers", []) or []
    reader_lines = "<br>".join([
        f"&nbsp;&nbsp;• <strong>{r.get('type','-')}</strong> (ID: {r.get('id','')})" 
        for r in readers
    ]) or "&nbsp;&nbsp;• No readers"
    
    # Get historical stats
    stats_html = ""
    if path_name in historical_data and len(historical_data[path_name]['timestamps']) >= 2:
        recent_data = historical_data[path_name]
        if len(recent_data['bytes_received']) >= 2:
            time_diff = (list(recent_data['timestamps'])[-1] - list(recent_data['timestamps'])[-2]).total_seconds()
            if time_diff > 0:
                rate_in = (list(recent_data['bytes_received'])[-1] - list(recent_data['bytes_received'])[-2]) / time_diff
                rate_out = (list(recent_data['bytes_sent'])[-1] - list(recent_data['bytes_sent'])[-2]) / time_diff
                stats_html = f"""
                <div style="background:#f8fafc;padding:12px;border-radius:8px;margin:10px 0">
                    <strong>📊 Current Rates:</strong><br>
                    &nbsp;&nbsp;• Incoming: <strong>{human_bytes(rate_in)}/s</strong><br>
                    &nbsp;&nbsp;• Outgoing: <strong>{human_bytes(rate_out)}/s</strong>
                </div>
                """
    
    html = f"""
    <div style="font-size:14px;line-height:1.8;background:white;padding:20px;border-radius:12px;border:1px solid #e5e7eb">
        <h3 style="margin:0 0 15px 0;color:#1f2937;border-bottom:2px solid #e5e7eb;padding-bottom:8px">
            🎯 {it.get('name','-')}
        </h3>
        
        <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:15px;margin-bottom:15px">
            <div>
                <strong>Status:</strong><br>
                <span style="color:{'#16a34a' if it.get('ready') else '#dc2626'};font-weight:600">
                    {'✅ Ready' if it.get('ready') else '❌ Not Ready'}
                </span>
            </div>
            <div>
                <strong>Up Time:</strong><br>
                <span style="color:#4b5563">{since(it.get('readyTime',''))}</span>
            </div>
            <div>
                <strong>Source Type:</strong><br>
                <span style="color:#4b5563">{src.get('type','-')}</span>
            </div>
        </div>
        
        {stats_html}
        
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:20px;margin:15px 0">
            <div>
                <strong>📊 Data Transfer:</strong><br>
                &nbsp;&nbsp;• Total In: <strong>{human_bytes(it.get('bytesReceived'))}</strong><br>
                &nbsp;&nbsp;• Total Out: <strong>{human_bytes(it.get('bytesSent'))}</strong>
            </div>
            <div>
                <strong>🎵 Tracks:</strong><br>
                &nbsp;&nbsp;• {', '.join(it.get('tracks',[])) or 'No tracks'}
            </div>
        </div>
        
        <div style="margin-top:15px">
            <strong>👥 Readers ({len(readers)}):</strong><br>
            {reader_lines}
        </div>
        
        <div style="margin-top:15px;padding:10px;background:#f1f5f9;border-radius:6px;font-size:12px;color:#64748b">
            <strong>Source ID:</strong> {src.get('id','N/A')}
        </div>
    </div>
    """
    return html

# Create the Gradio interface
with gr.Blocks(
    title="MediaMTX Real-time Dashboard",
    css="""
    .gradio-container { max-width: none !important; }
    .main-header { text-align: center; margin-bottom: 20px; }
    .control-row { background: #f8fafc; padding: 15px; border-radius: 10px; margin-bottom: 20px; }
    """
) as demo:
    with gr.Row(elem_classes=["main-header"]):
        gr.Markdown("""
        # 📺 MediaMTX Real-time Dashboard
        ### Monitor your MediaMTX paths with live bandwidth graphs and detailed analytics
        """)
    
    with gr.Row(elem_classes=["control-row"]):
        with gr.Column(scale=3):
            api_url = gr.Textbox(
                label="🔗 MediaMTX Control API Endpoint",
                value="http://localhost:9997/v3/paths/list",
                placeholder="http://<host>:9997/v3/paths/list",
                info="Enter your MediaMTX control API endpoint"
            )
        with gr.Column(scale=1):
            refresh_secs = gr.Slider(
                minimum=0, maximum=60, value=5, step=1, 
                label="⏱️ Auto-refresh (seconds)",
                info="0 = disabled"
            )
        with gr.Column(scale=1):
            refresh_btn = gr.Button("🔄 Refresh Now", variant="primary", size="lg")

    # Overview cards
    cards_html = gr.HTML(label="📊 Overview")
    
    # Real-time monitoring charts
    with gr.Row():
        bandwidth_plot = gr.Plot(label="📈 Real-time Bandwidth & Reader Monitoring")
    
    with gr.Row():
        status_plot = gr.Plot(label="🔍 Path Status Timeline")
    
    # Detailed table
    table = gr.Dataframe(
        headers=["Path","Ready","Up Time","Tracks","Total In","Total Out","Rate In","Rate Out","Readers","Types","Source"],
        interactive=False,
        wrap=True,
        label="📋 Detailed Path Information"
    )

    # Path details
    with gr.Row():
        with gr.Column(scale=1):
            path_pick = gr.Dropdown(
                label="🎯 Select Path for Details", 
                choices=[], 
                value=None,
                info="Choose a path to view detailed information"
            )
        with gr.Column(scale=3):
            details = gr.HTML(label="📄 Path Details")

    # Event handlers
    def refresh_data(api_url_val):
        return paths_list(api_url_val)

    def update_details(api_url_val, path_name):
        return path_details(api_url_val, path_name)

    # Initial load
    demo.load(refresh_data, [api_url], [cards_html, table, path_pick, bandwidth_plot, status_plot])
    
    # Manual refresh
    refresh_btn.click(refresh_data, [api_url], [cards_html, table, path_pick, bandwidth_plot, status_plot])
    
    # Path selection change
    path_pick.change(update_details, [api_url, path_pick], [details])

    # Auto-refresh timer setup (removed complex threading approach)
    # The timer component handles auto-refresh automatically
    
    # Auto-refresh using Gradio's built-in timer
    auto_refresh_timer = gr.Timer(5.0)  # Start with 5-second intervals
    
    def on_timer_tick(api_url_val):
        return refresh_data(api_url_val)
    
    def update_timer_settings(interval_val):
        """Update timer based on refresh interval setting"""
        if interval_val and interval_val > 0:
            # Enable timer with new interval
            return gr.update(value=float(interval_val), active=True)
        else:
            # Disable timer
            return gr.update(active=False)
    
    # Connect timer events
    refresh_secs.change(
        update_timer_settings,
        inputs=[refresh_secs], 
        outputs=[auto_refresh_timer]
    )
    
    # When timer ticks, refresh all data
    auto_refresh_timer.tick(
        on_timer_tick,
        inputs=[api_url],
        outputs=[cards_html, table, path_pick, bandwidth_plot, status_plot]
    )

if __name__ == "__main__":
    print("🚀 Starting MediaMTX Real-time Dashboard...")
    print("📊 Features:")
    print("  • Real-time bandwidth monitoring")
    print("  • Interactive time-series graphs") 
    print("  • Auto-refresh functionality")
    print("  • Path status timeline")
    print("  • Enhanced UI with statistics")
    print("\n🌐 Dashboard will be available at: http://localhost:7860")
    
    demo.launch(
        server_name="0.0.0.0", 
        server_port=7860,
        share=False,
        show_error=True,
        quiet=False
    )