import { getCompassLabel, getRoomAt, t2bXY } from './cameras.js';
import * as THREE from 'three';

export class HudUI {
  constructor(spec, callbacks) {
    this.spec = spec;
    this.cb = callbacks;
    this.hud = document.getElementById('hud');
    this.roomLabel = document.getElementById('room-label');
    this.compassLabel = document.getElementById('compass-label');
    this.doorPrompt = document.getElementById('door-prompt');
    this.doorPromptName = document.getElementById('door-prompt-name');
    this.shotBar = document.getElementById('shot-bar');
    this.comparePanel = document.getElementById('compare-panel');
    this.compareImg = document.getElementById('compare-img');
    this.compareBtn = document.getElementById('btn-compare');
    this.compareSlider = document.getElementById('compare-slider');
    this.minimap = document.getElementById('minimap');
    this.ctx = this.minimap.getContext('2d');
    this.activeShot = 0;

    this._buildShotButtons();
    this._bindControls();
  }

  _buildShotButtons() {
    this.shotBar.innerHTML = '';
    this.spec.photo_cameras.forEach((cam, i) => {
      const btn = document.createElement('button');
      btn.className = 'shot-btn' + (i === 0 ? ' active' : '');
      btn.textContent = `${i + 1} · ${cam.name}`;
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        this.cb.onSelectShot(i);
      });
      this.shotBar.appendChild(btn);
    });
  }

  _bindControls() {
    document.querySelectorAll('.mood-btn').forEach((btn) => {
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        this.setActiveMood(btn.dataset.mood);
        this.cb.onSelectMood(btn.dataset.mood);
      });
    });
    this.compareBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      const hidden = this.comparePanel.classList.toggle('hidden');
      this.compareBtn.classList.toggle('active', !hidden);
      if (!hidden) this.updateCompareImage(this.activeShot);
    });
    document.getElementById('compare-close').addEventListener('click', (e) => {
      e.stopPropagation();
      this.comparePanel.classList.add('hidden');
      this.compareBtn.classList.remove('active');
    });
    this.compareSlider.addEventListener('input', () => {
      this.compareImg.style.opacity = String(Number(this.compareSlider.value) / 100);
    });
    document.getElementById('btn-muxarabi').addEventListener('click', (e) => {
      e.stopPropagation();
      this.cb.onToggleMuxarabi();
    });
    const qBtn = document.getElementById('btn-quality');
    if (qBtn && this.cb.onToggleQuality) {
      qBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        const ultra = this.cb.onToggleQuality();
        qBtn.textContent = ultra ? 'Ultra (D5)' : 'Fast';
        qBtn.classList.toggle('active', ultra);
      });
    }
  }

  setVisible(vis) {
    this.hud.classList.toggle('hidden', !vis);
  }

  setActiveShot(idx) {
    this.activeShot = idx;
    this.shotBar.querySelectorAll('.shot-btn').forEach((b, i) => b.classList.toggle('active', i === idx));
    if (!this.comparePanel.classList.contains('hidden')) {
      this.updateCompareImage(idx);
    }
  }

  setActiveMood(mood) {
    document.querySelectorAll('.mood-btn').forEach((b) => b.classList.toggle('active', b.dataset.mood === mood));
  }

  updateCompareImage(idx) {
    const cam = this.spec.photo_cameras[idx];
    if (!cam) return;
    this.compareImg.src = `./${cam.ref_file}`;
    document.getElementById('compare-title').textContent = `Photo #${idx + 1} (${cam.name}) · © Joana França`;
  }

  update(camera, hoveredDoor) {
    const p = t2bXY(camera.position);
    const room = getRoomAt(p.x, p.y, this.spec.rooms);
    this.roomLabel.textContent = `${room.id} · ${room.name}`;
    this.compassLabel.textContent = getCompassLabel(camera);

    if (hoveredDoor) {
      this.doorPrompt.classList.remove('hidden');
      const act = hoveredDoor.isOpen ? 'Close' : 'Open';
      this.doorPromptName.textContent = `${act} ${hoveredDoor.spec.label}`;
    } else {
      this.doorPrompt.classList.add('hidden');
    }

    this._drawMinimap(camera, p);
  }

  _drawMinimap(camera, p) {
    const ctx = this.ctx;
    const W = this.minimap.width;
    const H = this.minimap.height;
    ctx.clearRect(0, 0, W, H);
    ctx.fillStyle = 'rgba(18,16,14,0.85)';
    ctx.fillRect(0, 0, W, H);

    const pad = 12;
    const s = Math.min((W - pad * 2) / 14.0, (H - pad * 2) / 12.0);
    // Flip Y so rear cobogós (Y=11.79) are on TOP, front ribbon window (Y=0) on BOTTOM matching plan_grid.png!
    const toPx = (bx, by) => [pad + bx * s, H - pad - by * s];

    // Draw rooms
    for (const r of this.spec.rooms) {
      const [x0, y0, x1, y1] = r.bounds;
      const [px0, py0] = toPx(x0, y1);
      const [px1, py1] = toPx(x1, y0);
      ctx.fillStyle = r.floor_mat === 'hydraulic_brasilia'
        ? 'rgba(86, 114, 82, 0.55)'
        : r.floor_mat === 'porcelain_kitchen'
          ? 'rgba(185, 180, 172, 0.35)'
          : 'rgba(166, 108, 56, 0.35)';
      ctx.fillRect(px0, py0, px1 - px0, py1 - py0);
      ctx.strokeStyle = 'rgba(244,239,230,0.45)';
      ctx.lineWidth = 1;
      ctx.strokeRect(px0, py0, px1 - px0, py1 - py0);
    }

    // Rear cobogó terracotta highlight bar
    ctx.strokeStyle = '#c9623b';
    ctx.lineWidth = 2.5;
    let [cx0, cy0] = toPx(0.21, 11.6);
    let [cx1, cy1] = toPx(12.8, 11.6);
    ctx.beginPath();
    ctx.moveTo(cx0, cy0); ctx.lineTo(cx1, cy1); ctx.stroke();

    // Front window cyan highlight bar
    ctx.strokeStyle = 'rgba(135, 196, 225, 0.85)';
    ctx.lineWidth = 2;
    [cx0, cy0] = toPx(0.3, 0.1);
    [cx1, cy1] = toPx(13.68, 0.1);
    ctx.beginPath();
    ctx.moveTo(cx0, cy0); ctx.lineTo(cx1, cy1); ctx.stroke();

    // Player FOV cone & dot
    const [ux, uy] = toPx(p.x, p.y);
    const dir = new THREE.Vector3();
    camera.getWorldDirection(dir);
    const fx = dir.x;
    const fy = -dir.z;
    const ang = Math.atan2(-fy, fx);
    ctx.fillStyle = 'rgba(201, 98, 59, 0.28)';
    ctx.beginPath();
    ctx.moveTo(ux, uy);
    ctx.arc(ux, uy, 22, ang - 0.52, ang + 0.52);
    ctx.closePath();
    ctx.fill();

    ctx.fillStyle = '#fff';
    ctx.beginPath();
    ctx.arc(ux, uy, 3.8, 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = '#c9623b';
    ctx.lineWidth = 1.6;
    ctx.stroke();

    // Tiny N/NE label
    ctx.fillStyle = 'rgba(244,239,230,0.65)';
    ctx.font = '9px sans-serif';
    ctx.fillText('NE 45° ↓ PARK', 10, H - 3);
    ctx.fillText('SW COBOGÓ ↑', W - 74, 10);
  }
}
