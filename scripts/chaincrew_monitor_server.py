#!/usr/bin/env python3
"""
ChainCrew Monitor Server - 独立ウィンドウ版（WebSocket統合）

ChainCrewフローの進捗をリアルタイム監視するUI
- 独立ウィンドウで起動（ブラウザタブではない）
- WebSocketサーバー内蔵（単体で完結動作）
- コンパクト表示（600x500px）

使用方法:
    python3 chaincrew_monitor_server.py [--port 8765]
"""

import asyncio
import http.server
import json
import os
import socketserver
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path
from datetime import datetime

try:
    import websockets
    from websockets.server import serve
    WEBSOCKETS_AVAILABLE = True
except ImportError:
    WEBSOCKETS_AVAILABLE = False

# グローバル変数
HTTP_PORT = 18766  # HTTPサーバーポート
WS_PORT = 8765     # WebSocketポート
SERVER = None
WS_SERVER = None
WS_CLIENTS = set()
STATE_FILE = Path(__file__).parent.parent / "demo" / "chaincrew-state.json"


HTML_TEMPLATE = '''<!DOCTYPE html>
<html lang="ja">
<head>
    <meta charset="UTF-8">
    <title>ChainCrew Monitor</title>
    <style>
        :root {
            --bg-base: #1e1e2e;
            --bg-surface: #313244;
            --bg-node: #45475a;
            --border: #585b70;
            --text-primary: #cdd6f4;
            --text-dim: #6c7086;
            --accent-cyan: #89dceb;
            --accent-green: #a6e3a1;
            --accent-purple: #cba6f7;
            --accent-yellow: #f9e2af;
            --accent-red: #f38ba8;
            --accent-blue: #89b4fa;
        }

        * { margin: 0; padding: 0; box-sizing: border-box; }

        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
            background: var(--bg-base);
            color: var(--text-primary);
            height: 100vh;
            display: flex;
            flex-direction: column;
            overflow: hidden;
            user-select: none;
        }

        header {
            background: var(--bg-surface);
            padding: 6px 12px;
            display: flex;
            justify-content: space-between;
            align-items: center;
            flex-shrink: 0;
            border-bottom: 1px solid var(--border);
        }

        .logo {
            display: flex;
            align-items: center;
            gap: 8px;
        }

        .logo-icon {
            width: 20px;
            height: 20px;
            background: linear-gradient(135deg, var(--accent-cyan), var(--accent-purple));
            border-radius: 4px;
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 11px;
        }

        .logo-text {
            font-size: 0.8rem;
            font-weight: 600;
            color: var(--accent-cyan);
        }

        .status-badge {
            display: flex;
            align-items: center;
            gap: 6px;
            padding: 3px 10px;
            background: var(--bg-node);
            border-radius: 12px;
            font-size: 0.7rem;
        }

        .status-dot {
            width: 6px;
            height: 6px;
            border-radius: 50%;
            background: var(--accent-red);
        }

        .status-dot.connected {
            background: var(--accent-green);
            box-shadow: 0 0 6px var(--accent-green);
            animation: pulse 2s infinite;
        }

        @keyframes pulse {
            0%, 100% { opacity: 1; }
            50% { opacity: 0.6; }
        }

        main {
            flex: 1;
            display: grid;
            grid-template-columns: 1fr 180px;
            gap: 8px;
            padding: 8px;
            min-height: 0;
            overflow: hidden;
        }

        .flow-panel {
            background: var(--bg-surface);
            border-radius: 8px;
            display: flex;
            flex-direction: column;
            overflow: hidden;
        }

        .panel-header {
            padding: 6px 10px;
            border-bottom: 1px solid var(--border);
            font-size: 0.65rem;
            text-transform: uppercase;
            letter-spacing: 1px;
            color: var(--text-dim);
            display: flex;
            justify-content: space-between;
            align-items: center;
            flex-shrink: 0;
        }

        .flow-content {
            flex: 1;
            padding: 8px;
            overflow-y: auto;
            display: flex;
            flex-direction: column;
            align-items: center;
            gap: 0;
        }

        .empty-state {
            flex: 1;
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            color: var(--text-dim);
            font-size: 0.75rem;
            text-align: center;
            gap: 8px;
        }

        .empty-icon {
            font-size: 2rem;
            opacity: 0.4;
        }

        .node-wrapper {
            display: flex;
            flex-direction: column;
            align-items: center;
        }

        .connector {
            width: 2px;
            height: 16px;
            background: var(--border);
        }

        .connector.active {
            background: var(--accent-cyan);
            box-shadow: 0 0 4px var(--accent-cyan);
        }

        .node {
            background: var(--bg-node);
            border: 1px solid var(--border);
            border-radius: 8px;
            padding: 8px 16px;
            min-width: 120px;
            text-align: center;
            position: relative;
            transition: all 0.2s;
        }

        .node.input-node {
            background: linear-gradient(135deg, rgba(203,166,247,0.2), rgba(137,220,235,0.15));
            border-color: var(--accent-purple);
        }

        .node.output-node {
            background: linear-gradient(135deg, rgba(166,227,161,0.2), rgba(166,227,161,0.1));
            border-color: var(--accent-green);
        }

        .node.processing {
            border-color: var(--accent-cyan);
            box-shadow: 0 0 12px rgba(137,220,235,0.3);
            animation: processingPulse 1.5s ease-in-out infinite;
        }

        @keyframes processingPulse {
            0%, 100% { transform: scale(1); }
            50% { transform: scale(1.02); }
        }

        .node.completed {
            border-color: var(--accent-green);
        }

        .node.failed {
            border-color: var(--accent-red);
        }

        .node.waiting {
            opacity: 0.4;
        }

        .node-icon {
            font-size: 1rem;
            margin-bottom: 2px;
        }

        .node-name {
            font-size: 0.7rem;
            font-weight: 600;
        }

        .node-role {
            font-size: 0.6rem;
            color: var(--text-dim);
        }

        .node-status {
            position: absolute;
            top: -4px;
            right: -4px;
            width: 14px;
            height: 14px;
            border-radius: 50%;
            background: var(--bg-base);
            border: 1px solid var(--border);
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 0.55rem;
        }

        .node.processing .node-status {
            background: var(--accent-cyan);
            border-color: var(--accent-cyan);
            animation: spin 1s linear infinite;
        }

        .node.completed .node-status {
            background: var(--accent-green);
            border-color: var(--accent-green);
        }

        .node.failed .node-status {
            background: var(--accent-red);
            border-color: var(--accent-red);
        }

        @keyframes spin {
            from { transform: rotate(0deg); }
            to { transform: rotate(360deg); }
        }

        .qa-badge {
            display: inline-block;
            padding: 1px 6px;
            border-radius: 8px;
            font-size: 0.5rem;
            font-weight: 700;
            margin-top: 4px;
        }

        .qa-badge.pass {
            background: rgba(166,227,161,0.2);
            color: var(--accent-green);
            border: 1px solid var(--accent-green);
        }

        .qa-badge.fail {
            background: rgba(243,139,168,0.2);
            color: var(--accent-red);
            border: 1px solid var(--accent-red);
        }

        .retry-badge {
            display: inline-block;
            padding: 1px 4px;
            border-radius: 6px;
            font-size: 0.5rem;
            font-weight: 600;
            background: rgba(249,226,175,0.2);
            color: var(--accent-yellow);
            border: 1px solid var(--accent-yellow);
            margin-left: 4px;
        }

        .agents-row {
            display: flex;
            justify-content: center;
            gap: 8px;
            flex-wrap: wrap;
        }

        .agent-branch {
            display: flex;
            flex-direction: column;
            align-items: center;
        }

        .branch-connector {
            width: 2px;
            height: 12px;
            background: var(--border);
        }

        .branch-connector.active {
            background: var(--accent-cyan);
        }

        .side-panel {
            display: flex;
            flex-direction: column;
            gap: 8px;
            min-height: 0;
        }

        .info-panel {
            background: var(--bg-surface);
            border-radius: 8px;
            overflow: hidden;
            flex-shrink: 0;
        }

        .info-body {
            padding: 6px 10px;
        }

        .info-row {
            display: flex;
            justify-content: space-between;
            padding: 4px 0;
            font-size: 0.65rem;
            border-bottom: 1px solid rgba(255,255,255,0.03);
        }

        .info-row:last-child {
            border-bottom: none;
        }

        .info-label {
            color: var(--text-dim);
        }

        .info-value {
            font-weight: 600;
            color: var(--accent-cyan);
        }

        .info-value.running {
            color: var(--accent-yellow);
            animation: blink 1s infinite;
        }

        .info-value.completed {
            color: var(--accent-green);
        }

        .info-value.failed {
            color: var(--accent-red);
        }

        @keyframes blink {
            0%, 100% { opacity: 1; }
            50% { opacity: 0.5; }
        }

        .progress-bar {
            height: 4px;
            background: var(--bg-node);
            border-radius: 2px;
            margin-top: 6px;
            overflow: hidden;
        }

        .progress-fill {
            height: 100%;
            background: linear-gradient(90deg, var(--accent-cyan), var(--accent-purple));
            border-radius: 2px;
            transition: width 0.3s;
        }

        .log-panel {
            background: var(--bg-surface);
            border-radius: 8px;
            flex: 1;
            display: flex;
            flex-direction: column;
            overflow: hidden;
            min-height: 0;
        }

        .log-body {
            flex: 1;
            overflow-y: auto;
            padding: 4px;
        }

        .log-entry {
            padding: 4px 6px;
            font-size: 0.6rem;
            font-family: 'SF Mono', Monaco, monospace;
            border-bottom: 1px solid rgba(255,255,255,0.02);
            animation: logSlide 0.2s ease;
        }

        @keyframes logSlide {
            from { opacity: 0; transform: translateX(-8px); }
            to { opacity: 1; transform: translateX(0); }
        }

        .log-time {
            color: var(--text-dim);
            margin-right: 4px;
        }

        .log-level {
            display: inline-block;
            padding: 0 4px;
            border-radius: 2px;
            font-size: 0.5rem;
            font-weight: 700;
            margin-right: 4px;
        }

        .log-level.info { background: rgba(137,220,235,0.15); color: var(--accent-cyan); }
        .log-level.warn { background: rgba(249,226,175,0.15); color: var(--accent-yellow); }
        .log-level.error { background: rgba(243,139,168,0.15); color: var(--accent-red); }
        .log-level.success { background: rgba(166,227,161,0.15); color: var(--accent-green); }

        .log-message {
            color: var(--text-primary);
            word-break: break-word;
        }

        .output-preview {
            margin-top: 6px;
            padding: 6px;
            background: var(--bg-node);
            border-radius: 4px;
            font-size: 0.6rem;
            font-family: 'SF Mono', Monaco, monospace;
            max-height: 50px;
            overflow-y: auto;
            white-space: pre-wrap;
            word-break: break-word;
            color: var(--accent-green);
        }

        ::-webkit-scrollbar {
            width: 4px;
        }

        ::-webkit-scrollbar-track {
            background: var(--bg-base);
        }

        ::-webkit-scrollbar-thumb {
            background: var(--border);
            border-radius: 2px;
        }
    </style>
</head>
<body>
    <header>
        <div class="logo">
            <div class="logo-icon">CC</div>
            <div class="logo-text">ChainCrew Monitor</div>
        </div>
        <div class="status-badge">
            <span class="status-dot" id="statusDot"></span>
            <span id="statusText">Waiting</span>
        </div>
    </header>

    <main>
        <div class="flow-panel">
            <div class="panel-header">
                <span>Data Flow</span>
            </div>
            <div class="flow-content" id="flowTree">
                <div class="empty-state">
                    <div class="empty-icon">CC</div>
                    <div>WebSocket: ws://localhost:WS_PORT_PLACEHOLDER<br>Waiting for task...</div>
                </div>
            </div>
        </div>

        <div class="side-panel">
            <div class="info-panel">
                <div class="panel-header">
                    <span>Task</span>
                    <span id="taskId">-</span>
                </div>
                <div class="info-body">
                    <div class="info-row">
                        <span class="info-label">Name</span>
                        <span class="info-value" id="taskName">-</span>
                    </div>
                    <div class="info-row">
                        <span class="info-label">Status</span>
                        <span class="info-value" id="taskStatus">Waiting</span>
                    </div>
                    <div class="info-row">
                        <span class="info-label">Progress</span>
                        <span class="info-value" id="progressText">0%</span>
                    </div>
                    <div class="progress-bar">
                        <div class="progress-fill" id="progressBar" style="width: 0%"></div>
                    </div>
                    <div class="output-preview" id="outputPreview" style="display: none;"></div>
                </div>
            </div>

            <div class="log-panel">
                <div class="panel-header">
                    <span>Log</span>
                    <span id="logCount">0</span>
                </div>
                <div class="log-body" id="logContainer"></div>
            </div>
        </div>
    </main>

    <script>
        const WS_PORT = WS_PORT_PLACEHOLDER;

        class ChainCrewMonitor {
            constructor() {
                this.ws = null;
                this.agents = new Map();
                this.retryCount = new Map();
                this.qaResults = new Map();
                this.currentTask = null;
                this.logCount = 0;
                this.taskCompleted = false;
                this.reconnectAttempts = 0;
                this.processedEventIds = new Set();
                this.init();
            }

            async init() {
                await this.loadStateFromFile();
                this.connect();
            }

            async loadStateFromFile() {
                try {
                    const response = await fetch('/state?' + Date.now());
                    if (response.ok) {
                        const state = await response.json();
                        if (state.events && state.events.length > 0) {
                            this.log(`Restored: ${state.events.length} events`, 'info');
                            state.events.forEach(event => this.handleEvent(event, true));
                        }
                    }
                } catch (e) {
                    console.log('State file not found');
                }
            }

            connect() {
                if (this.taskCompleted) {
                    document.getElementById('statusText').textContent = 'Completed';
                    return;
                }

                if (this.reconnectAttempts >= 10) {
                    document.getElementById('statusText').textContent = 'Failed';
                    return;
                }

                this.ws = new WebSocket(`ws://localhost:${WS_PORT}`);

                this.ws.onopen = () => {
                    document.getElementById('statusDot').classList.add('connected');
                    document.getElementById('statusText').textContent = 'Connected';
                    this.log('WebSocket connected', 'success');
                    this.reconnectAttempts = 0;
                };

                this.ws.onclose = () => {
                    document.getElementById('statusDot').classList.remove('connected');
                    if (this.taskCompleted) {
                        document.getElementById('statusText').textContent = 'Done';
                    } else {
                        this.reconnectAttempts++;
                        document.getElementById('statusText').textContent = `Retry ${this.reconnectAttempts}/10`;
                        if (this.reconnectAttempts < 10) {
                            setTimeout(() => this.connect(), 3000);
                        }
                    }
                };

                this.ws.onerror = () => {
                    if (this.reconnectAttempts === 0) {
                        this.log('Connection error', 'error');
                    }
                };

                this.ws.onmessage = (e) => {
                    try {
                        const data = JSON.parse(e.data);
                        this.handleEvent(data, false);
                    } catch (err) {
                        this.log('Invalid message', 'error');
                    }
                };
            }

            handleEvent(data, isFromFile = false) {
                const { event, payload } = data;

                const eventId = data.id || JSON.stringify(data);
                if (this.processedEventIds.has(eventId)) {
                    return;
                }
                this.processedEventIds.add(eventId);

                switch (event) {
                    case 'state_replay':
                        if (payload.events) {
                            const newEvents = payload.events.filter(e => {
                                const id = e.id || JSON.stringify(e);
                                return !this.processedEventIds.has(id);
                            });
                            if (newEvents.length > 0) {
                                this.log(`Replay: ${newEvents.length} events`, 'info');
                                newEvents.forEach(e => this.handleEvent(e));
                            }
                        }
                        break;
                    case 'task_started':
                        this.onTaskStarted(payload);
                        break;
                    case 'agent_started':
                        this.onAgentStarted(payload);
                        break;
                    case 'agent_completed':
                        this.onAgentCompleted(payload);
                        break;
                    case 'qa_result':
                        this.onQAResult(payload);
                        break;
                    case 'retry':
                        this.onRetry(payload);
                        break;
                    case 'task_completed':
                        this.onTaskCompleted(payload);
                        break;
                    case 'task_failed':
                        this.onTaskFailed(payload);
                        break;
                }
            }

            onTaskStarted(payload) {
                this.processedEventIds.clear();
                this.taskCompleted = false;
                this.reconnectAttempts = 0;

                this.currentTask = {
                    name: payload.task_name || 'Running',
                    status: 'running',
                    agents: payload.agents || []
                };
                this.agents.clear();
                this.retryCount.clear();
                this.qaResults.clear();

                document.getElementById('taskName').textContent = this.currentTask.name.substring(0, 12) + (this.currentTask.name.length > 12 ? '...' : '');
                document.getElementById('taskStatus').textContent = 'Running';
                document.getElementById('taskStatus').className = 'info-value running';
                document.getElementById('outputPreview').style.display = 'none';
                document.getElementById('statusDot').classList.add('connected');
                document.getElementById('statusText').textContent = 'Connected';

                this.log(`Task: ${this.currentTask.name}`, 'info');
                this.renderTree();
            }

            onAgentStarted(payload) {
                const id = payload.agent_id || payload.agent_name;
                this.agents.set(id, {
                    name: payload.agent_name,
                    status: 'processing'
                });
                this.log(`${payload.agent_name} started`, 'info');
                this.renderTree();
            }

            onAgentCompleted(payload) {
                const id = payload.agent_id || payload.agent_name;
                const agent = this.agents.get(id);
                if (agent) {
                    agent.status = 'completed';
                }
                this.log(`${payload.agent_name} done`, 'success');
                this.renderTree();
            }

            onQAResult(payload) {
                const id = payload.agent_id || payload.agent_name;
                this.qaResults.set(id, {
                    passed: payload.passed,
                    feedback: payload.feedback
                });

                const agent = this.agents.get(id);
                if (agent && !payload.passed) {
                    agent.status = 'failed';
                }

                this.log(`QA: ${payload.passed ? 'PASS' : 'FAIL'}`, payload.passed ? 'success' : 'error');
                this.renderTree();
            }

            onRetry(payload) {
                const id = payload.agent_id || payload.agent_name;
                const count = (this.retryCount.get(id) || 0) + 1;
                this.retryCount.set(id, count);

                const agent = this.agents.get(id);
                if (agent) {
                    agent.status = 'processing';
                }

                this.log(`Retry: ${payload.agent_name} (${count})`, 'warn');
                this.renderTree();
            }

            onTaskCompleted(payload) {
                this.currentTask.status = 'completed';
                this.taskCompleted = true;
                document.getElementById('taskStatus').textContent = 'Completed';
                document.getElementById('taskStatus').className = 'info-value completed';
                document.getElementById('progressBar').style.width = '100%';
                document.getElementById('progressText').textContent = '100%';

                if (payload.output) {
                    const preview = document.getElementById('outputPreview');
                    preview.style.display = 'block';
                    preview.textContent = typeof payload.output === 'string' ? payload.output : JSON.stringify(payload.output, null, 2);
                }

                this.log('Task completed', 'success');
                this.renderTree();
            }

            onTaskFailed(payload) {
                this.currentTask.status = 'failed';
                this.taskCompleted = true;
                document.getElementById('taskStatus').textContent = 'Failed';
                document.getElementById('taskStatus').className = 'info-value failed';

                this.log(`Failed: ${payload.error || 'unknown'}`, 'error');
                this.renderTree();
            }

            renderTree() {
                const tree = document.getElementById('flowTree');
                if (!this.currentTask) {
                    tree.innerHTML = `
                        <div class="empty-state">
                            <div class="empty-icon">CC</div>
                            <div>ws://localhost:${WS_PORT}<br>Waiting...</div>
                        </div>
                    `;
                    return;
                }

                const totalAgents = this.agents.size;
                const completedAgents = [...this.agents.values()].filter(a => a.status === 'completed').length;
                const progress = totalAgents > 0 ? Math.round((completedAgents / totalAgents) * 100) : 0;

                if (this.currentTask.status !== 'completed') {
                    document.getElementById('progressBar').style.width = progress + '%';
                    document.getElementById('progressText').textContent = progress + '%';
                }

                let html = '';

                // INPUT Node
                html += `
                    <div class="node-wrapper">
                        <div class="node input-node">
                            <div class="node-status">I</div>
                            <div class="node-icon">IN</div>
                            <div class="node-name">${this.currentTask.name.substring(0, 15)}${this.currentTask.name.length > 15 ? '...' : ''}</div>
                        </div>
                    </div>
                    <div class="connector active"></div>
                `;

                // Agent Nodes
                if (this.agents.size > 0) {
                    html += '<div class="agents-row">';
                    for (const [id, agent] of this.agents) {
                        const retry = this.retryCount.get(id);
                        const qa = this.qaResults.get(id);

                        let statusIcon = '-';
                        if (agent.status === 'processing') statusIcon = '*';
                        else if (agent.status === 'completed') statusIcon = 'O';
                        else if (agent.status === 'failed') statusIcon = 'X';

                        const shortName = agent.name.length > 10 ? agent.name.substring(0, 10) + '..' : agent.name;

                        html += `
                            <div class="agent-branch">
                                <div class="branch-connector ${agent.status === 'completed' ? 'active' : ''}"></div>
                                <div class="node ${agent.status}">
                                    <div class="node-status">${statusIcon}</div>
                                    <div class="node-icon">AG</div>
                                    <div class="node-name">
                                        ${shortName}
                                        ${retry ? `<span class="retry-badge">${retry}</span>` : ''}
                                    </div>
                                    ${qa ? `<div class="qa-badge ${qa.passed ? 'pass' : 'fail'}">${qa.passed ? 'PASS' : 'FAIL'}</div>` : ''}
                                </div>
                            </div>
                        `;
                    }
                    html += '</div>';
                    html += `<div class="connector ${this.currentTask.status === 'completed' ? 'active' : ''}"></div>`;
                }

                // OUTPUT Node
                const outputClass = this.currentTask.status === 'completed' ? 'output-node' :
                                   this.currentTask.status === 'failed' ? 'failed' : 'waiting';
                html += `
                    <div class="node-wrapper">
                        <div class="node ${outputClass}">
                            <div class="node-status">${this.currentTask.status === 'completed' ? 'O' : this.currentTask.status === 'failed' ? 'X' : '-'}</div>
                            <div class="node-icon">OUT</div>
                            <div class="node-name">Output</div>
                        </div>
                    </div>
                `;

                tree.innerHTML = html;
            }

            log(message, level = 'info') {
                const container = document.getElementById('logContainer');
                const entry = document.createElement('div');
                entry.className = 'log-entry';

                const time = new Date().toLocaleTimeString('ja-JP', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
                entry.innerHTML = `
                    <span class="log-time">${time}</span>
                    <span class="log-level ${level}">${level.substring(0, 4).toUpperCase()}</span>
                    <span class="log-message">${message}</span>
                `;

                container.insertBefore(entry, container.firstChild);
                this.logCount++;
                document.getElementById('logCount').textContent = this.logCount;

                while (container.children.length > 30) {
                    container.removeChild(container.lastChild);
                }
            }
        }

        const monitor = new ChainCrewMonitor();

        // State file polling (for when WebSocket is not connected)
        let lastEventCount = 0;
        setInterval(async () => {
            try {
                const response = await fetch('/state?' + Date.now());
                if (response.ok) {
                    const state = await response.json();
                    const events = state.events || [];
                    if (events.length > lastEventCount) {
                        // New events detected
                        const newEvents = events.slice(lastEventCount);
                        newEvents.forEach(e => monitor.handleEvent(e, true));
                        lastEventCount = events.length;
                    }
                }
            } catch (e) {
                // Ignore polling errors
            }
        }, 2000);  // Poll every 2 seconds

        // Debug
        window.testEvent = (event, payload) => monitor.handleEvent({ event, payload });

        window.runDemo = () => {
            const events = [
                { event: 'task_started', payload: { task_name: 'LP Production' } },
                { event: 'agent_started', payload: { agent_name: 'copywriter', agent_id: 'a1' } },
                { event: 'agent_completed', payload: { agent_name: 'copywriter', agent_id: 'a1' } },
                { event: 'qa_result', payload: { agent_name: 'copywriter', agent_id: 'a1', passed: true } },
                { event: 'agent_started', payload: { agent_name: 'editor', agent_id: 'a2' } },
                { event: 'agent_completed', payload: { agent_name: 'editor', agent_id: 'a2' } },
                { event: 'qa_result', payload: { agent_name: 'editor', agent_id: 'a2', passed: false, feedback: 'weak' } },
                { event: 'retry', payload: { agent_name: 'editor', agent_id: 'a2', attempt: 1 } },
                { event: 'agent_started', payload: { agent_name: 'editor', agent_id: 'a2' } },
                { event: 'agent_completed', payload: { agent_name: 'editor', agent_id: 'a2' } },
                { event: 'qa_result', payload: { agent_name: 'editor', agent_id: 'a2', passed: true } },
                { event: 'task_completed', payload: { output: 'output/lp.html' } }
            ];

            events.forEach((e, i) => setTimeout(() => monitor.handleEvent(e), i * 800));
        };

        console.log('ChainCrew Monitor ready');
        console.log('Demo: runDemo()');
    </script>
</body>
</html>'''


class MonitorHandler(http.server.SimpleHTTPRequestHandler):
    """ChainCrew Monitor HTTPハンドラー"""

    def log_message(self, format, *args):
        pass  # ログ出力を抑制

    def do_GET(self):
        if self.path == '/' or self.path.startswith('/?'):
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.end_headers()
            # WS_PORTをHTMLに埋め込み
            html = HTML_TEMPLATE.replace('WS_PORT_PLACEHOLDER', str(WS_PORT))
            self.wfile.write(html.encode('utf-8'))

        elif self.path.startswith('/state'):
            # 状態ファイルを読み込み
            self.send_response(200)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.end_headers()
            try:
                if STATE_FILE.exists():
                    data = STATE_FILE.read_text(encoding='utf-8')
                    self.wfile.write(data.encode('utf-8'))
                else:
                    self.wfile.write(b'{"events":[]}')
            except Exception:
                self.wfile.write(b'{"events":[]}')

        else:
            self.send_error(404)


def open_app_window(port: int):
    """独立ウィンドウでブラウザを開く"""
    url = f'http://localhost:{port}'

    chrome_paths = [
        '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
        '/Applications/Chromium.app/Contents/MacOS/Chromium',
    ]

    import tempfile
    temp_profile = tempfile.mkdtemp(prefix='chaincrew_chrome_')

    for chrome in chrome_paths:
        if os.path.exists(chrome):
            subprocess.Popen([
                chrome,
                f'--app={url}',
                f'--user-data-dir={temp_profile}',
                '--window-size=600,500',
                '--window-position=100,100',
            ])
            return

    # Chromeがない場合はデフォルトブラウザ
    webbrowser.open(url)


def run_http_server(port: int):
    """HTTPサーバーを起動"""
    global SERVER

    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer(('', port), MonitorHandler) as server:
        SERVER = server
        server.serve_forever()


def load_state_events():
    """状態ファイルから過去のイベントを読み込む"""
    try:
        if STATE_FILE.exists():
            data = json.loads(STATE_FILE.read_text(encoding='utf-8'))
            return data.get('events', [])
    except Exception as e:
        print(f"[Monitor] State load error: {e}")
    return []


async def ws_handler(websocket):
    """WebSocket接続ハンドラ"""
    global WS_CLIENTS
    WS_CLIENTS.add(websocket)
    print(f"[Monitor] Client connected. Total: {len(WS_CLIENTS)}")

    # 接続時に過去のイベントを送信
    events = load_state_events()
    if events:
        replay = json.dumps({
            "event": "state_replay",
            "payload": {"events": events}
        }, ensure_ascii=False)
        await websocket.send(replay)
        print(f"[Monitor] Sent {len(events)} past events to client")

    try:
        async for message in websocket:
            # クライアントからのメッセージを他のクライアントにブロードキャスト
            for client in WS_CLIENTS:
                if client != websocket:
                    try:
                        await client.send(message)
                    except Exception:
                        pass
    except Exception:
        pass
    finally:
        WS_CLIENTS.discard(websocket)
        print(f"[Monitor] Client disconnected. Total: {len(WS_CLIENTS)}")


async def run_ws_server(port: int):
    """WebSocketサーバーを起動"""
    global WS_SERVER

    if not WEBSOCKETS_AVAILABLE:
        print("[Monitor] websockets not installed. Run: pip install websockets")
        return

    try:
        WS_SERVER = await serve(ws_handler, "localhost", port, ping_interval=30, ping_timeout=10)
        print(f"[Monitor] WebSocket server started at ws://localhost:{port}")
        await WS_SERVER.wait_closed()
    except OSError as e:
        if "Address already in use" in str(e):
            print(f"[Monitor] Port {port} already in use - connecting to existing server")
        else:
            raise


def main():
    global WS_PORT, HTTP_PORT

    # 引数解析
    args = sys.argv[1:]
    i = 0
    while i < len(args):
        if args[i] == '--port' and i + 1 < len(args):
            WS_PORT = int(args[i + 1])
            i += 2
        elif args[i] == '--http-port' and i + 1 < len(args):
            HTTP_PORT = int(args[i + 1])
            i += 2
        else:
            i += 1

    print(f"ChainCrew Monitor Server (Integrated)")
    print(f"  HTTP: http://localhost:{HTTP_PORT}")
    print(f"  WebSocket: ws://localhost:{WS_PORT}")

    # HTTPサーバーをバックグラウンドで起動
    http_thread = threading.Thread(target=run_http_server, args=(HTTP_PORT,), daemon=True)
    http_thread.start()

    # 独立ウィンドウを開く（少し待ってから）
    import time
    time.sleep(0.5)
    open_app_window(HTTP_PORT)

    # WebSocketサーバーをメインスレッドで起動
    try:
        asyncio.run(run_ws_server(WS_PORT))
    except KeyboardInterrupt:
        print("\n[Monitor] Shutting down...")
        sys.exit(0)


if __name__ == '__main__':
    main()
