import { getCompassLabel, getRoomAt, t2bXY } from './cameras.js';
import * as THREE from 'three';

export function detectTouchMode() {
  const q = new URLSearchParams(window.location.search).get('touch');
  if (q === '1') return true;
  if (q === '0') return false;
  return window.matchMedia('(pointer: coarse)').matches || ('ontouchstart' in window && navigator.maxTouchPoints > 0);
}

export class HudUI {
  constructor(spec, callbacks) {
    this.spec = spec;
    this.cb = callbacks;
    this.isTouch = detectTouchMode();
    document.body.classList.toggle('is-touch', this.isTouch);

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
    this.mobileMenuBtn = document.getElementById('btn-mobile-menu');
    this.actionsDrawer = document.getElementById('actions-drawer');
    this.minimapBtn = document.getElementById('btn-minimap');
    this.fullscreenBtn = document.getElementById('btn-fullscreen');
    this.minimapWrap = document.querySelector('.hud-bottom-right');
    this.minimap = document.getElementById('minimap');
    this.ctx = this.minimap.getContext('2d');
    this.activeShot = 0;

    if (this.minimapWrap && (window.innerWidth <= 768 || window.innerHeight <= 500)) {
      this.minimapWrap.classList.add('mobile-collapsed');
    }

    this._buildShotButtons();
    this._bindControls();
    this._bindMobileControls();
    this._bindJoystick(
      document.getElementById('joy-move'),
      document.getElementById('joy-move-knob'),
      (x, y) => this.cb.onMoveJoystick?.(x, y),
    );
    this._bindJoystick(
      document.getElementById('joy-look'),
      document.getElementById('joy-look-knob'),
      (x, y) => this.cb.onLookJoystick?.(x, y),
    );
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
      if (!hidden) {
        this.updateCompareImage(this.activeShot);
        this.closeMobileMenu();
      }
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

  closeMobileMenu() {
    if (!this.actionsDrawer || !this.mobileMenuBtn) return;
    this.actionsDrawer.classList.remove('open');
    this.mobileMenuBtn.setAttribute('aria-expanded', 'false');
    this.mobileMenuBtn.classList.remove('active');
  }

  _bindMobileControls() {
    if (this.doorPrompt) {
      this.doorPrompt.addEventListener('click', (e) => {
        e.stopPropagation();
        this.cb.onInteractDoor?.();
      });
      this.doorPrompt.addEventListener('touchstart', (e) => e.stopPropagation(), { passive: true });
    }
    if (this.mobileMenuBtn && this.actionsDrawer) {
      this.mobileMenuBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        const open = this.actionsDrawer.classList.toggle('open');
        this.mobileMenuBtn.setAttribute('aria-expanded', String(open));
        this.mobileMenuBtn.classList.toggle('active', open);
      });
    }
    if (this.minimapBtn && this.minimapWrap) {
      this.minimapBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        const collapsed = this.minimapWrap.classList.toggle('mobile-collapsed');
        this.minimapBtn.classList.toggle('active', !collapsed);
        this.closeMobileMenu();
      });
    }
    if (this.fullscreenBtn) {
      if (!document.documentElement.requestFullscreen) {
        this.fullscreenBtn.style.display = 'none';
      } else {
        const syncFs = () => {
          const isFs = Boolean(document.fullscreenElement);
          this.fullscreenBtn.classList.toggle('active', isFs);
          this.fullscreenBtn.textContent = isFs ? 'Exit Fullscreen' : 'Fullscreen';
        };
        this.fullscreenBtn.addEventListener('click', (e) => {
          e.stopPropagation();
          if (document.fullscreenElement) {
            document.exitFullscreen?.().catch(() => {});
          } else {
            document.documentElement.requestFullscreen?.().catch(() => {});
          }
          this.closeMobileMenu();
        });
        document.addEventListener('fullscreenchange', syncFs);
      }
    }
  }

  _bindJoystick(el, knobEl, onChange) {
    if (!el || !knobEl) return;
    const ring = el.querySelector('.joy-ring') || el;
    let activeTouchId = null;
    let activePointerId = null;

    const reset = () => {
      activeTouchId = null;
      activePointerId = null;
      knobEl.style.transform = 'translate3d(0, 0, 0)';
      el.classList.remove('active');
      onChange(0, 0);
    };

    const applyClientPos = (clientX, clientY) => {
      const rect = ring.getBoundingClientRect();
      const cx = rect.left + rect.width * 0.5;
      const cy = rect.top + rect.height * 0.5;
      const maxR = Math.max(20, rect.width * 0.36);
      let dx = clientX - cx;
      let dy = clientY - cy;
      const dist = Math.hypot(dx, dy);
      if (dist > maxR) {
        dx = (dx / dist) * maxR;
        dy = (dy / dist) * maxR;
      }
      knobEl.style.transform = `translate3d(${dx.toFixed(1)}px, ${dy.toFixed(1)}px, 0)`;
      let nx = dx / maxR;
      let ny = -dy / maxR; // UP = +1
      if (Math.hypot(nx, ny) < 0.07) {
        nx = 0;
        ny = 0;
      }
      onChange(nx, ny);
    };

    el.addEventListener('touchstart', (e) => {
      if (activeTouchId !== null) return;
      const t = e.changedTouches[0];
      if (!t) return;
      e.preventDefault();
      e.stopPropagation();
      activeTouchId = t.identifier;
      el.classList.add('active');
      applyClientPos(t.clientX, t.clientY);
    }, { passive: false });

    el.addEventListener('touchmove', (e) => {
      if (activeTouchId === null) return;
      for (const t of e.changedTouches) {
        if (t.identifier === activeTouchId) {
          e.preventDefault();
          e.stopPropagation();
          applyClientPos(t.clientX, t.clientY);
          break;
        }
      }
    }, { passive: false });

    const onTouchEnd = (e) => {
      if (activeTouchId === null) return;
      for (const t of e.changedTouches) {
        if (t.identifier === activeTouchId) {
          e.preventDefault();
          e.stopPropagation();
          reset();
          break;
        }
      }
    };
    el.addEventListener('touchend', onTouchEnd, { passive: false });
    el.addEventListener('touchcancel', onTouchEnd, { passive: false });

    // Non-touch pointer fallback for desktop ?touch=1 preview testing
    el.addEventListener('pointerdown', (e) => {
      if (e.pointerType === 'touch' || activePointerId !== null) return;
      e.preventDefault();
      e.stopPropagation();
      activePointerId = e.pointerId;
      el.setPointerCapture?.(e.pointerId);
      el.classList.add('active');
      applyClientPos(e.clientX, e.clientY);
    });
    el.addEventListener('pointermove', (e) => {
      if (e.pointerType === 'touch' || e.pointerId !== activePointerId) return;
      e.preventDefault();
      e.stopPropagation();
      applyClientPos(e.clientX, e.clientY);
    });
    const onPtrEnd = (e) => {
      if (e.pointerType === 'touch' || e.pointerId !== activePointerId) return;
      e.stopPropagation();
      reset();
    };
    el.addEventListener('pointerup', onPtrEnd);
    el.addEventListener('pointercancel', onPtrEnd);

    window.addEventListener('blur', reset);
    document.addEventListener('visibilitychange', () => {
      if (document.hidden) reset();
    });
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

    // Draw rooms (exact polygon for slanted east wall rooms!)
    for (const r of this.spec.rooms) {
      ctx.fillStyle = r.floor_mat === 'hydraulic_brasilia'
        ? 'rgba(86, 114, 82, 0.55)'
        : r.floor_mat === 'porcelain_kitchen'
          ? 'rgba(185, 180, 172, 0.35)'
          : 'rgba(166, 108, 56, 0.35)';
      ctx.strokeStyle = 'rgba(244,239,230,0.45)';
      ctx.lineWidth = 1;
      if (Array.isArray(r.polygon) && r.polygon.length >= 3) {
        ctx.beginPath();
        r.polygon.forEach(([px, py], i) => {
          const [sx, sy] = toPx(px, py);
          if (i === 0) ctx.moveTo(sx, sy);
          else ctx.lineTo(sx, sy);
        });
        ctx.closePath();
        ctx.fill();
        ctx.stroke();
      } else {
        const [x0, y0, x1, y1] = r.bounds;
        const [px0, py0] = toPx(x0, y1);
        const [px1, py1] = toPx(x1, y0);
        ctx.fillRect(px0, py0, px1 - px0, py1 - py0);
        ctx.strokeRect(px0, py0, px1 - px0, py1 - py0);
      }
    }

    // Orthogonal tall kitchen cabinetry wedge outline (front aligned X=11.18, back flush with slanted wall)
    const sb = this.spec.outer_bounds.slanted_wall_bottom;
    const st = this.spec.outer_bounds.slanted_wall_top;
    const sxAt = (y) => sb[0] + ((y - sb[1]) / (st[1] - sb[1])) * (st[0] - sb[0]);
    ctx.fillStyle = 'rgba(244, 239, 230, 0.14)';
    ctx.strokeStyle = 'rgba(244, 239, 230, 0.35)';
    ctx.lineWidth = 0.8;
    ctx.beginPath();
    [[11.18, 5.20], [sxAt(5.20), 5.20], [sxAt(10.48), 10.48], [11.18, 10.48]].forEach(([px, py], i) => {
      const [x, y] = toPx(px, py);
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.closePath();
    ctx.fill();
    ctx.stroke();

    // Bold slanted east party wall + Main/Service door ticks
    ctx.strokeStyle = '#f4efe6';
    ctx.lineWidth = 2.4;
    let [sw0x, sw0y] = toPx(sb[0], sb[1]);
    let [sw1x, sw1y] = toPx(st[0], st[1]);
    ctx.beginPath();
    ctx.moveTo(sw0x, sw0y); ctx.lineTo(sw1x, sw1y); ctx.stroke();

    ctx.strokeStyle = '#c9623b';
    ctx.lineWidth = 2.6;
    for (const [dy0, dy1] of [[3.74, 4.60], [10.62, 11.40]]) {
      const [d0x, d0y] = toPx(sxAt(dy0), dy0);
      const [d1x, d1y] = toPx(sxAt(dy1), dy1);
      ctx.beginPath();
      ctx.moveTo(d0x, d0y); ctx.lineTo(d1x, d1y); ctx.stroke();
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
