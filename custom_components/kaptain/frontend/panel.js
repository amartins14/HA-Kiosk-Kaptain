// Kiosk Kaptain fleet panel. Plain web component, no build step; every change goes through
// admin-only kaptain/... WebSocket commands, and the tablet list streams live from
// kaptain/subscribe_fleet. Styled with Home Assistant's theme variables.
// Every control comes from the bundled ha-panel-kit copy, which returns Home Assistant's own
// elements (so themes and other customisations apply exactly); the panel creates no ha-*
// elements itself, and no browser controls.
import {helpLabel, tooltip, hideTip, tipShown, onTipHide, sel, loadHa, button, iconButton, textField, page, tabs, toggleGroup, switchToggle,
  checkbox, radioGroup, numberField, kitCss} from './ha-panel-kit-0.5.6/index.js';
import qrcode from './qrcode-generator-2.0.4/qrcode.mjs';

const ICONS = {
  back: 'M20,11V13H8L13.5,18.5L12.08,19.92L4.16,12L12.08,4.08L13.5,5.5L8,11H20Z',
  chevron: 'M8.59,16.58L13.17,12L8.59,7.41L10,6L16,12L10,18L8.59,16.58Z',
  tablet: 'M19,18H5V6H19M21,4H3C1.89,4 1,4.89 1,6V18A2,2 0 0,0 3,20H21A2,2 0 0,0 23,18V6C23,4.89 22.1,4 21,4Z',
  pending: 'M12,20A8,8 0 0,0 20,12A8,8 0 0,0 12,4A8,8 0 0,0 4,12A8,8 0 0,0 12,20M12,2A10,10 0 0,1 22,12A10,10 0 0,1 12,22C6.47,22 2,17.5 2,12A10,10 0 0,1 12,2M12.5,7V12.25L17,14.92L16.25,16.15L11,13V7H12.5Z',
  block: 'M12,2A10,10 0 0,0 2,12A10,10 0 0,0 12,22A10,10 0 0,0 22,12A10,10 0 0,0 12,2M4,12A8,8 0 0,1 12,4C13.85,4 15.55,4.63 16.9,5.69L5.69,16.9C4.63,15.55 4,13.85 4,12M12,20C10.15,20 8.45,19.37 7.1,18.31L18.31,7.1C19.37,8.45 20,10.15 20,12A8,8 0 0,1 12,20Z',
  down: 'M7.41,8.58L12,13.17L16.59,8.58L18,10L12,16L6,10L7.41,8.58Z',
  up: 'M7.41,15.41L12,10.83L16.59,15.41L18,14L12,8L6,14L7.41,15.41Z',
  plus: 'M19,13H13V19H11V13H5V11H11V5H13V11H19V13Z',
  minus: 'M19,13H5V11H19V13Z',
  open: 'M14,3V5H17.59L7.76,14.83L9.17,16.24L19,6.41V10H21V3M19,19H5V5H12V3H5C3.89,3 3,3.9 3,5V19A2,2 0 0,0 5,21H19A2,2 0 0,0 21,19V12H19V19Z',
  reload: 'M17.65,6.35C16.2,4.9 14.21,4 12,4A8,8 0 0,0 4,12A8,8 0 0,0 12,20C15.73,20 18.84,17.45 19.73,14H17.65C16.83,16.33 14.61,18 12,18A6,6 0 0,1 6,12A6,6 0 0,1 12,6C13.66,6 15.14,6.69 16.22,7.78L13,11H20V4L17.65,6.35Z',
  wake: 'M12,7A5,5 0 0,1 17,12A5,5 0 0,1 12,17A5,5 0 0,1 7,12A5,5 0 0,1 12,7M11,1H13V4H11V1M11,20H13V23H11V20M1,11H4V13H1V11M20,11H23V13H20V11M4.22,5.64L5.64,4.22L7.76,6.34L6.34,7.76L4.22,5.64M16.24,17.66L17.66,16.24L19.78,18.36L18.36,19.78L16.24,17.66M4.22,18.36L6.34,16.24L7.76,17.66L5.64,19.78L4.22,18.36M16.24,6.34L18.36,4.22L19.78,5.64L17.66,7.76L16.24,6.34Z',
  power: 'M16.56,5.44L15.11,6.89C16.84,7.94 18,9.83 18,12A6,6 0 0,1 12,18A6,6 0 0,1 6,12C6,9.83 7.16,7.94 8.88,6.88L7.44,5.44C5.36,6.88 4,9.28 4,12A8,8 0 0,0 12,20A8,8 0 0,0 20,12C20,9.28 18.64,6.88 16.56,5.44M13,3H11V13H13',
  capture: 'M19,19H15V21H19A2,2 0 0,0 21,19V15H19M19,3H15V5H19V9H21V5A2,2 0 0,0 19,3M5,5H9V3H5A2,2 0 0,0 3,5V9H5M5,15H3V19A2,2 0 0,0 5,21H9V19H5V15Z',
  dashboard: 'M13,3V9H21V3M13,21H21V11H13M3,21H11V15H3M3,13H11V3H3V13Z',
  lock: 'M12,17A2,2 0 0,0 14,15C14,13.89 13.1,13 12,13A2,2 0 0,0 10,15A2,2 0 0,0 12,17M18,8A2,2 0 0,1 20,10V20A2,2 0 0,1 18,22H6A2,2 0 0,1 4,20V10C4,8.89 4.9,8 6,8H7V6A5,5 0 0,1 12,1A5,5 0 0,1 17,6V8H18M12,3A3,3 0 0,0 9,6V8H15V6A3,3 0 0,0 12,3Z',
  camera: 'M4,4H7L9,2H15L17,4H20A2,2 0 0,1 22,6V18A2,2 0 0,1 20,20H4A2,2 0 0,1 2,18V6A2,2 0 0,1 4,4M12,7A5,5 0 0,0 7,12A5,5 0 0,0 12,17A5,5 0 0,0 17,12A5,5 0 0,0 12,7M12,9A3,3 0 0,1 15,12A3,3 0 0,1 12,15A3,3 0 0,1 9,12A3,3 0 0,1 12,9Z',
  remove: 'M6,19A2,2 0 0,0 8,21H16A2,2 0 0,0 18,19V7H6V19M8,9H16V19H8V9M15.5,4L14.5,3H9.5L8.5,4H5V6H19V4H15.5Z',
  copy: 'M19,21H8V7H19M19,5H8A2,2 0 0,0 6,7V21A2,2 0 0,0 8,23H19A2,2 0 0,0 21,21V7A2,2 0 0,0 19,5M16,1H4A2,2 0 0,0 2,3V17H4V3H16V1Z',
  close: 'M19,6.41L17.59,5L12,10.59L6.41,5L5,6.41L10.59,12L5,17.59L6.41,19L12,13.41L17.59,19L19,17.59L13.41,12L19,6.41Z',
  apk: 'M5,20H19V18H5M19,9H15V3H9V9H5L12,16L19,9Z',
  qr: 'M3,11H5V13H3V11M11,5H13V9H11V5M9,11H13V15H11V13H9V11M15,11H17V13H19V11H21V13H19V15H21V19H19V21H17V19H13V21H11V17H15V15H17V13H15V11M19,19V15H17V19H19M15,3H21V9H15V3M17,5V7H19V5H17M3,3H9V9H3V3M5,5V7H7V5H5M3,15H9V21H3V15M5,17V19H7V17H5Z',
  remote: 'M10,9A1,1 0 0,1 11,8A1,1 0 0,1 12,9V13.47L13.21,13.6L18.15,15.79C18.68,16.03 19,16.56 19,17.14V21.5C18.97,22.32 18.32,22.97 17.5,23H11C10.62,23 10.26,22.85 10,22.57L5.1,18.37L5.84,17.6C6.03,17.39 6.3,17.28 6.58,17.28H6.8L10,19V9M11,5A4,4 0 0,1 15,9C15,10.5 14.2,11.77 13,12.46V11.24C13.61,10.69 14,9.89 14,9A3,3 0 0,0 11,6A3,3 0 0,0 8,9C8,9.89 8.39,10.69 9,11.24V12.46C7.8,11.77 7,10.5 7,9A4,4 0 0,1 11,5Z',
};

// Keys the live screen passes to the tablet (KeyboardEvent.key → the tablet's key name).
const REMOTE_KEYS = {Enter: 'enter', Backspace: 'backspace', Delete: 'delete', Tab: 'tab', Escape: 'back',
  ArrowLeft: 'left', ArrowRight: 'right', ArrowUp: 'up', ArrowDown: 'down', Home: 'home', End: 'end'};
const TABS = [['overview', 'Overview'], ['control', 'Control'], ['dashboard', 'Dashboard'], ['screen', 'Screen'], ['kiosk', 'Kiosk'], ['camera', 'Camera'], ['voice', 'Voice']];
const RETURN_CHOICES = [[0, 'Never: stay where they left it'], [60, 'After 1 minute without a touch'], [120, 'After 2 minutes'],
  [300, 'After 5 minutes'], [600, 'After 10 minutes'], [1800, 'After 30 minutes'], [3600, 'After 1 hour']];
const KIOSK_STATES = {
  off: 'Normal app', launcher: 'Home app', launcher_not_default: 'Not chosen as Home app yet', locked: 'Locked',
  pinned: 'Pinned (screen pinning)', pin_requested: 'Waiting for pinning to be confirmed on the tablet',
  lock_failed: 'Lock failed', temporarily_unlocked: 'Unlocked for 5 minutes from the tablet',
};
const CAMERA_STATES = {off: 'Off', starting: 'Starting', running: 'Running', permission_required: 'Camera permission needed on the tablet',
  unavailable: 'No usable camera'};
const VOICE_STATES = {idle: 'Ready', listening: 'Listening', processing: 'Thinking', responding: 'Answering', error: 'Error'};
const NOISE_LEVELS = [['0', 'Off'], ['1', 'Low'], ['2', 'Medium'], ['3', 'High'], ['4', 'Highest']];
const WAKE_SENSITIVITIES = [['normal', 'Normal (the model’s own)'], ['low', 'Lower: fewer false wakes'], ['lowest', 'Lowest: fewest false wakes, say the word clearly']];

const css = `
:host{display:block;min-height:100%;background:var(--primary-background-color);color:var(--primary-text-color);font-family:var(--paper-font-body1_-_font-family,Roboto,sans-serif)}
main{max-width:1200px;margin:0 auto;padding:16px 16px 96px;box-sizing:border-box}
.card{background:var(--card-background-color);border-radius:var(--ha-card-border-radius,12px);border:1px solid var(--divider-color);margin:0 0 16px;overflow:hidden}
.head{display:flex;gap:12px;align-items:flex-start;padding:16px 16px 12px}
.head h2{font-size:17px;font-weight:500;margin:2px 0 4px}
.head p{margin:0;font-size:14px;line-height:1.4;color:var(--secondary-text-color)}
.icon{flex:none;width:40px;height:40px;border-radius:50%;display:grid;place-items:center;background:rgba(var(--rgb-primary-color,3,169,244),.15);color:var(--primary-color)}
.icon.warn{background:rgba(var(--rgb-warning-color,255,166,0),.18);color:var(--warning-color,#ffa600)}
.icon.muted{background:var(--secondary-background-color);color:var(--secondary-text-color)}
.icon svg,.chev{width:24px;height:24px;fill:currentColor}
.hcard{margin:0 0 16px}
.tip{font-weight:400;text-transform:none;letter-spacing:normal}
.cols{display:block}
.single{max-width:760px;margin:0 auto}
@media (min-width:1100px){.cols{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:0 16px;align-items:start}}
.choice{display:flex;gap:12px;align-items:flex-start;padding:10px 0;cursor:pointer}
.choice .sub{margin-top:2px}
.tcard .live{color:var(--error-color,#db4437);font-weight:500}
.tgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:16px;margin:0 0 16px}
.agroup{margin:4px 4px 8px;font-size:13px;font-weight:500;text-transform:uppercase;letter-spacing:.05em;color:var(--secondary-text-color)}
.tcard{margin:0;display:flex;flex-direction:column}
.tcard .top{display:flex;align-items:center;gap:8px;padding:8px 8px 8px 12px}
.tcard .top .title{flex:1;min-width:0;cursor:pointer}
.thumb{position:relative;aspect-ratio:16/10;background:var(--secondary-background-color);display:grid;place-items:center;cursor:pointer;overflow:hidden}
.thumb img{width:100%;height:100%;object-fit:contain;display:block}
.thumb.stale img{opacity:.3}
.thumb .ph{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:4px;padding:12px;text-align:center;font-size:13px;color:var(--secondary-text-color)}
.thumb .ph svg{width:32px;height:32px;fill:currentColor;opacity:.6}
.thumb .ph.bad{color:var(--warning-color,#ffa600)}
.tcard .when{font-size:12px;color:var(--secondary-text-color);padding:6px 12px 0}
.tcard .chips{padding:0 12px 12px}
.group{padding:16px 16px 4px;font-size:13px;font-weight:500;text-transform:uppercase;letter-spacing:.05em;color:var(--secondary-text-color);border-top:1px solid var(--divider-color)}
.row{display:flex;align-items:center;gap:12px;padding:10px 16px;min-height:56px;box-sizing:border-box;border-top:1px solid var(--divider-color)}
.head+.row,.group+.row{border-top:0}
.grow{flex:1;min-width:0}
.title{font-weight:500;overflow-wrap:anywhere}
.sub{font-size:13px;color:var(--secondary-text-color);overflow-wrap:anywhere;margin-top:2px}
.avatar{flex:none;position:relative;width:40px;height:40px;border-radius:50%;display:grid;place-items:center;background:var(--secondary-background-color);color:var(--secondary-text-color)}
.avatar svg{width:22px;height:22px;fill:currentColor}
.avatar .dot{position:absolute;right:0;bottom:0;width:12px;height:12px;border-radius:50%;border:2px solid var(--card-background-color);background:var(--disabled-color,#888)}
.avatar .dot.on{background:var(--success-color,#43a047)}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:6px}
.chip{font-size:12px;padding:2px 8px;border-radius:999px;background:var(--secondary-background-color);color:var(--secondary-text-color);white-space:nowrap}
.chip.on{background:rgba(var(--rgb-success-color,67,160,71),.18);color:var(--success-color,#43a047)}
.chip.warn{background:rgba(var(--rgb-warning-color,255,166,0),.18);color:var(--warning-color,#ffa600)}
.vrow{align-items:flex-start}
.vrow .title{overflow-wrap:anywhere}
.chip .x{color:inherit;text-decoration:none;font-weight:600}
.chip.info{background:rgba(var(--rgb-primary-color,3,169,244),.15);color:var(--primary-color)}
.actions-inline{display:flex;gap:8px;flex-wrap:wrap;justify-content:flex-end}
.toolbar{display:flex;gap:8px;flex-wrap:wrap;padding:0 16px 16px}
label.field{display:block;font-size:13px;color:var(--secondary-text-color);margin-bottom:6px}
.fields{display:flex;flex-wrap:wrap;gap:12px 16px;padding:0 16px 16px}
.fields>div{flex:1;min-width:200px}
.fields>div.narrow{flex:0 1 140px;min-width:110px}
.hint{margin:0;padding:0 16px 12px;font-size:13px;color:var(--secondary-text-color);line-height:1.45}
.qrbox{display:flex;justify-content:center;margin:8px 0 12px}
.qr{width:min(320px,70vw);height:auto;image-rendering:pixelated;border-radius:8px}
.toggle{display:flex;align-items:center;gap:12px;padding:10px 16px;border-top:1px solid var(--divider-color);cursor:pointer}
.head+.toggle,.hint+.toggle{border-top:0}
.toggle+.hint{padding-top:12px;border-top:1px solid var(--divider-color)}
.card.disabled .toggle{opacity:.55;cursor:default}
.toggle>.hpk-switch,.toggle>ha-selector{flex:none}
/* HA's switch is a 56px box with its 28px track in the middle: keep the row 28px tall and centre the box on it, so the track lines up with its label. */
.toggle>ha-selector{height:28px;display:flex;align-items:center}
.radios{padding:0 16px 8px}
.radios .title{font-weight:500}
.allpick{display:inline-flex;align-items:center;gap:8px;cursor:pointer;padding:0 8px;min-height:40px;color:var(--primary-color);font-weight:500}
.status{margin:0 0 16px;padding:12px 16px;border-radius:8px;font-size:14px;background:rgba(var(--rgb-success-color,67,160,71),.15)}
.status.error{background:rgba(var(--rgb-error-color,219,68,55),.15);color:var(--error-color,#db4437)}
.steps{margin:0;padding:0 16px 16px 36px;line-height:1.6;font-size:14px}
.steps code{font-family:var(--code-font-family,monospace);background:var(--secondary-background-color);padding:1px 6px;border-radius:6px;overflow-wrap:anywhere}
.clickable{cursor:pointer}
.clickable:hover,.clickable:focus-visible{background:var(--secondary-background-color);outline:none}
.chev{color:var(--secondary-text-color);flex:none}
.facts{display:grid;grid-template-columns:minmax(120px,max-content) 1fr;gap:8px 16px;padding:0 16px 16px;font-size:14px}
.facts dt{color:var(--secondary-text-color)}
.facts dd{margin:0;overflow-wrap:anywhere}
.zone{display:flex;align-items:center;gap:12px;flex-wrap:wrap;padding:16px;border-top:1px solid var(--divider-color)}
.zone:first-child{border-top:0}
.shot{display:block;width:100%;height:auto;border-top:1px solid var(--divider-color);background:#000}
.preview{display:block;width:100%;max-height:70vh;object-fit:contain;background:#000}
.remote-view{position:relative;display:flex;justify-content:center;align-items:center;min-height:240px;background:#000;outline:none;touch-action:none;user-select:none;-webkit-user-select:none;cursor:pointer}
.remote-view:focus-visible{box-shadow:inset 0 0 0 2px var(--primary-color)}
.remote-view img{position:relative;z-index:1;display:block;max-width:100%;max-height:75vh;width:auto;height:auto;-webkit-user-drag:none;pointer-events:none}
.remote-wait{position:absolute;inset:0;display:grid;place-items:center;color:#9aa0a6;font-size:14px}
.type-row{display:flex;gap:8px;align-items:center;padding:12px 16px;flex-wrap:wrap}.type-row>:first-child{flex:1;min-width:200px}
.empty{padding:0 16px 16px;color:var(--secondary-text-color);font-size:14px}
.steplist{display:flex;flex-direction:column;gap:8px;padding:0 16px}
.stepline{display:grid;grid-template-columns:56px minmax(0,140px) minmax(0,1fr) 40px;align-items:center;gap:12px;padding:8px 8px 8px 12px;border:1px solid var(--divider-color);border-radius:12px}
.stepline .num{font-size:13px;font-weight:500;color:var(--secondary-text-color)}
.stepline .lvl,.stepline .dur{align-self:start}
.stepline .num,.stepline .del{align-self:start;height:56px;display:flex;align-items:center}
.stepline{padding-bottom:0}
.stephead{display:grid;grid-template-columns:56px minmax(0,140px) minmax(0,1fr) 40px;gap:12px;padding:0 9px 0 13px;font-size:12px;color:var(--secondary-text-color)}
.stephead span:first-child{grid-column:2}
.stepline .mlabel{display:none;font-size:12px;color:var(--secondary-text-color);margin-bottom:4px}
.stepline .dur{min-width:0}
.stepline .durbox{display:flex;align-items:center;gap:8px;min-width:0}
.stepline .durbox .hpk-num{width:150px;flex:none}
.stepline ha-selector{display:block;min-width:0}
.stepline .saver{grid-column:2/4}.stepline .saver>.toggle{padding:4px 0 8px}.stepline .toggle>ha-selector{display:flex}
.addrow{display:flex;align-items:center;gap:12px;padding:8px 16px 16px}
.addrow .note{font-size:13px;color:var(--secondary-text-color)}
@media (max-width:600px){.stephead{display:none}.stepline .mlabel{display:block}.stepline{grid-template-columns:1fr 40px;grid-template-areas:"num del" "lvl lvl" "dur dur" "sav sav"}.stepline .saver{grid-area:sav}.stepline .num{grid-area:num}.stepline .lvl{grid-area:lvl}.stepline .dur{grid-area:dur}.stepline .del{grid-area:del}}
.hist{padding:4px 16px 16px}
.hrow{display:grid;grid-template-columns:72px 1fr;align-items:center;gap:10px;margin:6px 0}
.hrow .lbl{font-size:13px;color:var(--secondary-text-color)}
.hbar{position:relative;height:16px;border-radius:4px;background:var(--secondary-background-color);overflow:hidden}
.hbar span{position:absolute;top:0;bottom:0}
.hbar .on{background:var(--success-color,#43a047)}
.hbar .off{background:rgba(var(--rgb-error-color,219,68,55),.55)}
.hbar .mot{background:var(--warning-color,#ffa600)}
.hbar .quiet{background:rgba(127,127,127,.25)}
.hscale{display:grid;grid-template-columns:72px 1fr;gap:10px;font-size:11px;color:var(--secondary-text-color)}
.hscale div{display:flex;justify-content:space-between}
.bulk{position:sticky;bottom:0;z-index:3;padding:12px 16px 14px;margin:0 -4px;border-radius:12px;background:var(--card-background-color);border:1px solid var(--primary-color);box-shadow:0 6px 24px rgba(0,0,0,.25)}
.bulk .who{display:flex;align-items:center;gap:8px}
.bulk .who .grow{min-width:0}
.bulk .count{font-weight:500}
.bulk .names{font-size:13px;color:var(--secondary-text-color);overflow-wrap:anywhere}
.bulk h3{font-size:13px;font-weight:500;margin:12px 0 8px}
.bulk .hint{font-size:12px;color:var(--secondary-text-color);margin:0 0 8px}
.bulk .grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(120px,1fr));gap:8px}
.bulk .grid>*,.bulk .grid .hpk-tipwrap>*{width:100%}
.dialog .targets{font-size:13px;margin:0 0 12px;padding:8px 12px;border-radius:8px;background:var(--secondary-background-color);overflow-wrap:anywhere}
.scrim{position:fixed;inset:0;z-index:10;background:rgba(0,0,0,.45)}
.dialog{position:fixed;z-index:11;left:50%;top:50%;transform:translate(-50%,-50%);width:min(460px,calc(100vw - 32px));max-height:calc(100vh - 32px);overflow:auto;box-sizing:border-box;background:var(--card-background-color);color:var(--primary-text-color);border-radius:var(--ha-dialog-border-radius,24px);box-shadow:0 12px 40px rgba(0,0,0,.4);padding:24px}
.dialog h2{margin:0 0 12px;font-size:20px;font-weight:400}
.dialog p{margin:0 0 12px;line-height:1.45;color:var(--secondary-text-color)}
.dialog .fields{padding:0;flex-direction:column}
.dialog .actions{display:flex;justify-content:flex-end;gap:8px;margin-top:20px;flex-wrap:wrap}
@media (max-width:600px){.row,.head{flex-wrap:wrap}.actions-inline{width:100%}.head>.actions-inline{justify-content:flex-start}.facts{grid-template-columns:1fr}.facts dt{margin-top:4px}.hrow,.hscale{grid-template-columns:56px 1fr}}
`;

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else if (key === 'value' || key === 'checked') node[key] = value;
    else if (value === true) node.setAttribute(key, '');
    else if (value !== false && value != null) node.setAttribute(key, value);
  }
  node.append(...children.flat(Infinity).filter(child => child != null && child !== false));
  return node;
}

function svg(path, cls) {
  const ns = 'http://www.w3.org/2000/svg';
  const node = document.createElementNS ? document.createElementNS(ns, 'svg') : document.createElement('svg');
  node.setAttribute('viewBox', '0 0 24 24');
  node.setAttribute('aria-hidden', 'true');
  if (cls) node.setAttribute('class', cls);
  const p = document.createElementNS ? document.createElementNS(ns, 'path') : document.createElement('path');
  p.setAttribute('d', path);
  node.append(p);
  return node;
}

// A settings row with a switch: HA's own switch (ha-selector boolean) inside HA. Tapping
// anywhere on the row toggles it, except on the switch itself or a "?" icon.
function switchRow(hass, name, title, value, onChange, {disabled = false} = {}) {
  const control = disabled ? switchToggle({checked: false, disabled: true, label: name})
    : haField(hass, {boolean: {}}, !!value, v => onChange(!!v), name);
  return el('div', {class: 'toggle', 'aria-disabled': disabled ? 'true' : null,
    onclick: e => { if (!disabled && !e.composedPath().some(n => n === control || n.classList?.contains?.('help'))) onChange(!value); }},
  el('div', {class: 'grow'}, el('div', {class: 'title'}, title)), control);
}

const clone = value => JSON.parse(JSON.stringify(value));
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

const KAPTAIN_PACKAGE = 'io.github.amartins14.kaptain';
const INSTALL_STATES = {downloading: ['info', 'Downloading app'], installing: ['info', 'Installing app'],
  waiting: ['warn', 'Confirm the install on the tablet'], failed: ['warn', 'App install failed']};

// A QR code for text, as an SVG (black on white, with the quiet zone scanners need).
function qrSvg(text) {
  const qr = qrcode(0, 'L');
  qrcode.stringToBytes = s => Array.from(new TextEncoder().encode(s));
  qr.addData(text, 'Byte');
  qr.make();
  const n = qr.getModuleCount();
  let d = '';
  for (let r = 0; r < n; r += 1) for (let c = 0; c < n; c += 1) if (qr.isDark(r, c)) d += `M${c + 4},${r + 4}h1v1h-1z`;
  const ns = 'http://www.w3.org/2000/svg';
  const node = document.createElementNS(ns, 'svg');
  node.setAttribute('viewBox', `0 0 ${n + 8} ${n + 8}`);
  node.setAttribute('class', 'qr');
  node.setAttribute('role', 'img');
  node.setAttribute('aria-label', 'Setup QR code');
  const bg = document.createElementNS(ns, 'rect');
  bg.setAttribute('width', String(n + 8));
  bg.setAttribute('height', String(n + 8));
  bg.setAttribute('fill', '#fff');
  const dots = document.createElementNS(ns, 'path');
  dots.setAttribute('d', d);
  dots.setAttribute('fill', '#000');
  node.append(bg, dots);
  return node;
}

// Compares "1.2.3" versions: negative when a is older than b.
function versionCmp(a, b) {
  const pa = String(a).split('.').map(n => parseInt(n, 10) || 0);
  const pb = String(b).split('.').map(n => parseInt(n, 10) || 0);
  for (let i = 0; i < Math.max(pa.length, pb.length); i += 1) if ((pa[i] || 0) !== (pb[i] || 0)) return (pa[i] || 0) - (pb[i] || 0);
  return 0;
}

const megabytes = bytes => `${(bytes / 1048576).toFixed(1)} MB`;
const appLabel = a => a.package ? `${a.package === KAPTAIN_PACKAGE ? 'Kiosk Kaptain' : a.package} ${a.version_name || a.version_code || ''}`.trim() : a.file;

function plural(count, word, many = `${word}s`) {
  return `${count} ${count === 1 ? word : many}`;
}

// "just now", "5 min ago", "3 h ago", then a date.
// "?" help: the kit's helpLabel (the shared help-icon spec). The tooltip shows on hover,
// focus or tap; it's appended to the panel's shadow root.
const hl = (label, text) => helpLabel(label, text);

// HA's own field (<ha-selector>, the same fields as automations) through the kit's sel():
// inside HA it is HA's control; until HA has loaded it, the kit's themed control stands in.
// HA's select values are strings, so the callers convert. A cleared (null) value is ignored.
function haField(hass, selector, value, onChange, ariaLabel, opts = {}) {
  return sel(hass, selector, value, v => { if (v != null) onChange(v); }, {ariaLabel, ...opts});
}

// A "WxH" size with its sides in order, to compare sizes whatever the orientation.
const dims = size => size.split('x').map(Number).sort((a, b) => a - b).join('x');

// A dropdown of [value, label] pairs as HA's select field.
function haSelect(hass, options, value, onChange, ariaLabel) {
  return haField(hass, {select: {mode: 'dropdown', options: options.map(([v, label]) => ({value: String(v), label}))}},
    String(value), onChange, ariaLabel, {required: true});
}

// HA's <ha-button> with a leading icon (the kit's button).
function haButton(label, icon, onClick, {disabled = false} = {}) {
  return button(label, {appearance: 'plain', size: 'small', icon, onClick, disabled});
}

// HA's button in the panel's four looks: primary (the main action), normal, text (a quiet
// action such as Cancel) and danger. icon is an MDI path.
const LOOKS = {primary: ['accent', 'brand'], normal: ['filled', 'brand'], text: ['plain', 'brand'],
  danger: ['plain', 'danger'], dangerFill: ['accent', 'danger']};
function btn(label, onClick, {look = 'normal', disabled = false, icon, id, cls, tip, ariaLabel} = {}) {
  const [appearance, variant] = LOOKS[look];
  const b = button(label, {appearance, variant, icon, disabled, onClick});
  if (id) b.id = id;
  if (cls) b.classList?.add?.(cls);
  if (ariaLabel) b.setAttribute('aria-label', ariaLabel);
  return tip ? tooltip(b, tip) : b;
}

// HA's round icon button; label is its accessible name and tooltip.
const ibtn = (path, label, onClick, {disabled = false, cls} = {}) => iconButton({path, label, onClick, disabled, class: cls});

// Inside Home Assistant's frontend its card helpers can build HA's own cards.
function nativeHistory() {
  return typeof window !== 'undefined' && typeof customElements !== 'undefined' &&
    (typeof window.loadCardHelpers === 'function' || !!customElements.get?.('partial-panel-resolver'));
}

// HA defines loadCardHelpers once its dashboard code has loaded, which a custom panel
// opened directly has not done yet: load that code the way HA's panel router does.
async function cardHelpers() {
  if (typeof window.loadCardHelpers !== 'function') {
    const resolver = document.createElement('partial-panel-resolver');
    const getRoutes = resolver._getRoutes || resolver.getRoutes;
    await getRoutes?.call(resolver, [{component_name: 'lovelace', url_path: 'kaptain-history'}])?.routes?.['kaptain-history']?.load?.();
  }
  if (typeof window.loadCardHelpers !== 'function') throw new Error('Home Assistant card helpers unavailable');
  return window.loadCardHelpers();
}

// Time of day for today, date and time otherwise.
function clock(iso) {
  const d = new Date(iso);
  const today = new Date().toDateString() === d.toDateString();
  return today ? d.toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'}) : d.toLocaleString([], {dateStyle: 'medium', timeStyle: 'short'});
}

function ago(iso, now = Date.now()) {
  if (!iso) return 'never';
  const seconds = Math.max(0, Math.round((now - new Date(iso).getTime()) / 1000));
  if (seconds < 60) return 'just now';
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)} h ago`;
  return new Date(iso).toLocaleString([], {dateStyle: 'medium', timeStyle: 'short'});
}

// Milliseconds as seconds for people: 0.06 s, 2.4 s, 12 s.
function seconds(ms) {
  const s = ms / 1000;
  return `${s < 0.1 ? s.toFixed(2) : s < 10 ? s.toFixed(1) : Math.round(s)} s`;
}

function duration(seconds) {
  if (seconds % 3600 === 0) return `${seconds / 3600} h`;
  if (seconds % 60 === 0) return `${seconds / 60} min`;
  return `${seconds} s`;
}

// One line about the hardware and software, for list rows and dialogs.
function deviceLine(t) {
  return [
    [t.manufacturer, t.model].filter(Boolean).join(' '),
    t.android_version ? `Android ${t.android_version}` : null,
    t.app_version ? `app ${t.app_version}` : null,
  ].filter(Boolean).join(' · ');
}

// When a history state began: HA's compact format ("lu", epoch seconds) or ISO strings.
function stateTime(s) {
  if (typeof s.lu === 'number') return s.lu * 1000;
  return new Date(s.last_updated || s.last_changed).getTime();
}

// History states into [start, end, state] fractions of the last `hours`.
function segments(states, hours = 24, now = Date.now()) {
  const from = now - hours * 3600e3;
  const out = [];
  (states || []).forEach((s, i) => {
    const start = Math.max(from, stateTime(s) || from);
    const end = i + 1 < states.length ? Math.min(now, stateTime(states[i + 1])) : now;
    if (end > start) out.push([(start - from) / (now - from), (end - from) / (now - from), s.s ?? s.state]);
  });
  return out;
}

class KaptainPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({mode: 'open'});
    this.tablets = null;
    this.areas = [];
    this.dashboards = [];
    this.openId = null;       // Tablet shown in the detail view.
    this.tab = 'overview';
    this.draft = null;        // Unsaved edits in the detail view.
    this.overlay = null;      // Open dialog.
    this.captureFailed = {};  // installation_id -> {reason, at} of the last failed capture.
    this.fleetView = 'screen'; // Fleet cards show the screen capture or the live camera.
    this.fleetCams = 'all';    // Camera view: 'all' tablets (temporary streaming) or 'security' only.
    this._camImgs = new Map(); // installation_id -> live <img>, kept across renders.
    this.selected = new Set();
    this.showRejected = false;
    this.history = {};        // installation_id -> {online: [...], motion: [...], at}
    this.preview = null;  // Signed live-preview URL while watching.
    this.snapshotUrl = null;
    this.message = {text: 'Loading…', error: false};
    this.addEventListener('keydown', event => {
      if (event.key === 'Escape' && tipShown()) hideTip();
      if (event.key === 'Escape' && this.overlay) { event.preventDefault(); this.dismiss(false); }
    });
    onTipHide(() => { if (this._deferred && !this.overlay) setTimeout(() => this.renderSoon(), 0); });
  }


  // HA lifecycle ---------------------------------------------------------------------------
  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (this._histCard?.el) this._histCard.el.hass = hass;
    if (first) this.start();
  }

  // On phones HA hides its sidebar: HA's header (the kit's page()) then shows its ☰ button.
  set narrow(narrow) {
    if (this._narrow === narrow) return;
    this._narrow = narrow;
    if (this._haLoaded) this.render();
  }

  connectedCallback() {
    if (this._hass && !this._unsub) this.start();
    // Keep "last seen" and history bars current without extra server traffic.
    this._tick = setInterval(() => this.renderSoon(), 30000);
  }

  disconnectedCallback() {
    clearInterval(this._tick);
    this.stopRemote();
    this.stopPreview();
    this.stopCameras();
    this.stop();
  }

  async start() {
    if (this._starting) return;
    this._starting = true;
    try {
      // HA loads its elements lazily: register every one the kit uses before the first
      // render, so each control is HA's own element from the start.
      await loadHa(this._hass).catch(() => false);
      this._haLoaded = true;
      const [areas, dashboards] = await Promise.all([
        this._hass.callWS({type: 'config/area_registry/list'}),
        this._hass.callWS({type: 'lovelace/dashboards/list'}).catch(() => []),
      ]);
      this.areas = areas.map(a => ({id: a.area_id, name: a.name})).sort((a, b) => a.name.localeCompare(b.name));
      this.dashboards = dashboards.map(d => ({path: `/${d.url_path}`, title: d.title || d.url_path}));
      this._unsub = await this._hass.connection.subscribeMessage(event => {
        this.tablets = event.tablets;
        if (this.message.text === 'Loading…') this.message = {text: '', error: false};
        if (this.openId && !this.find(this.openId)) this.close();
        this.followLiveChanges();
        for (const id of [...this.selected]) if (!this.find(id)) this.selected.delete(id);
        this.renderSoon();
      }, {type: 'kaptain/subscribe_fleet'});
    } catch (err) {
      this.message = {text: err.message || 'Could not load tablets.', error: true};
      this.render();
    } finally {
      this._starting = false;
    }
  }

  stop() {
    const unsub = this._unsub;
    this._unsub = null;
    if (unsub) Promise.resolve(unsub()).catch(() => {});
  }

  // Live updates must not rebuild the page while a dialog is open or a field is being typed
  // in (it would drop focus and the cursor): defer them until the dialog closes or the field
  // loses focus.
  renderSoon() {
    const active = this.shadowRoot.activeElement;
    // Only fields you type in count: a focused HA button or tab must not hold updates back.
    const typing = active && ['INPUT', 'TEXTAREA', 'HA-INPUT', 'HA-TEXTAREA', 'HA-SELECTOR'].includes(active.tagName);
    if (this.overlay || typing || tipShown()) { this._deferred = true; return; }
    this.render();
  }

  flush() {
    if (this._deferred && !this.overlay) setTimeout(() => this.renderSoon(), 0);
  }

  // Helpers ----------------------------------------------------------------------------------
  find(id) {
    return (this.tablets || []).find(t => t.installation_id === id);
  }

  areaName(id) {
    return this.areas.find(a => a.id === id)?.name || null;
  }

  say(text, error = false) {
    this.message = {text, error};
    clearTimeout(this._clear);
    if (text && !error) this._clear = setTimeout(() => { this.message = {text: ''}; this.render(); }, 5000);
  }

  async act(payload, done) {
    this.busy = true;
    this.render();
    try {
      const result = await this._hass.callWS(payload);
      if (done) this.say(typeof done === 'function' ? done(result) : done);
      return result || true;
    } catch (err) {
      this.say(err.message || 'Something went wrong.', true);
      return false;
    } finally {
      this.busy = false;
      this.render();
    }
  }

  // Runs an action on tablets and reports how many acknowledged it.
  async action(ids, action, params = {}, verb = action) {
    const result = await this.act({type: 'kaptain/tablet/action', installation_ids: ids, action, params}, r => {
      const results = Object.values(r.results);
      const ok = results.filter(x => x.result === 'ok').length;
      const failed = results.length - ok;
      const reasons = [...new Set(results.filter(x => x.result !== 'ok').map(x => x.error || x.result))];
      return failed ? `${verb}: ${ok} done, ${failed} not (${reasons.join(', ')}).` : `${verb}: done on ${plural(ok, 'tablet')}.`;
    });
    return result;
  }

  navigate(path) {
    history.pushState(null, '', path);
    window.dispatchEvent(new CustomEvent('location-changed', {detail: {replace: false}}));
  }

  moreInfo(entityId) {
    this.dispatchEvent(new CustomEvent('hass-more-info', {detail: {entityId}, bubbles: true, composed: true}));
  }

  open(tablet, tab = 'overview') {
    this.stopCameras();
    this.stopRemote();
    this.controlOn = tab === 'control';
    this.fleetView = 'screen';
    this.snapshotUrl = null;
    this.openId = tablet.installation_id;
    this.tab = tab;
    this.resetDraft(tablet);
    this.say('');
    this.loadHistory(tablet);
    this.render();
    this.toTop();
  }

  // The draft remembers what it started from (base): Save sends only what was edited, and
  // an unedited draft follows changes made elsewhere (automations, other admins, bulk).
  resetDraft(tablet) {
    this.draft = {name: tablet.display_name, area_id: tablet.area_id || '', settings: clone(tablet.settings), pin: '',
      base: {name: tablet.display_name, area_id: tablet.area_id || '', settings: clone(tablet.settings)}};
  }

  followLiveChanges() {
    const t = this.openId && this.find(this.openId);
    if (t && this.draft && !this.dirty()) this.resetDraft(t);
  }

  // A new page or tab starts at the top (live updates keep the scroll position).
  toTop() {
    this._page?.scrollToTop?.();
    window.scrollTo?.(0, 0);
  }

  close() {
    this.stopPreview();
    this.stopRemote();
    this.controlOn = false;
    this.openId = null;
    this.draft = null;
    this.render();
    this.toTop();
  }

  // Dialogs --------------------------------------------------------------------------------
  dialog(spec) {
    return new Promise(resolve => {
      this.overlay = {...spec, resolve};
      this.render();
      // HA's button can't take focus until it has drawn; a failure here must never stop the dialog.
      const target = this.shadowRoot.querySelector?.('.dialog .confirm');
      Promise.resolve(target?.updateComplete).then(() => target?.focus?.()).catch(() => {});
    });
  }

  dismiss(result) {
    const overlay = this.overlay;
    this.overlay = null;
    this.render();
    overlay?.resolve?.(result);
  }

  async adopt(tablet) {
    const form = {name: tablet.display_name, area_id: ''};
    const ok = await this.dialog({
      title: 'Adopt tablet',
      text: `${deviceLine(tablet)}${tablet.user_name ? `, signed in as ${tablet.user_name}` : ''}. Adopting adds it to Home Assistant as a device.`,
      form: {name: true, area: true, values: form},
      confirm: 'Adopt',
    });
    if (!ok) return;
    const payload = {type: 'kaptain/tablet/adopt', installation_id: tablet.installation_id, name: form.name.trim() || tablet.display_name};
    if (form.area_id) payload.area_id = form.area_id;
    await this.act(payload, `Adopted ${payload.name}.`);
  }

  async reject(tablet) {
    const ok = await this.dialog({
      title: `Reject ${tablet.display_name}?`,
      text: 'The tablet keeps showing its dashboard but is no longer managed, and its Home Assistant device is removed. It stays listed under Rejected, so you can allow it again later.',
      confirm: 'Reject', danger: true,
    });
    if (ok && await this.act({type: 'kaptain/tablet/reject', installation_id: tablet.installation_id}, `Rejected ${tablet.display_name}.`)) this.close();
  }

  async remove(tablet) {
    const ok = await this.dialog({
      title: `Remove ${tablet.display_name}?`,
      text: 'Forgets the tablet and removes its Home Assistant device and history link. If the app connects again, it shows up as waiting for adoption.',
      confirm: 'Remove', danger: true,
    });
    if (ok && await this.act({type: 'kaptain/tablet/remove', installation_id: tablet.installation_id}, `Removed ${tablet.display_name}.`)) this.close();
  }

  // Detail view: what changed and how to save it -------------------------------------------------
  changes() {
    const t = this.find(this.openId);
    if (!t || !this.draft) return null;
    const d = this.draft;
    const patch = {};
    for (const section of ['dashboard', 'screen', 'kiosk', 'motion', 'camera', 'voice']) {
      if (!same(d.base.settings[section], d.settings[section])) patch[section] = clone(d.settings[section]);
    }
    if (patch.kiosk) delete patch.kiosk.has_pin;
    if (d.pin) (patch.kiosk ||= {}).pin = d.pin;
    const update = {};
    if (d.name.trim() && d.name.trim() !== d.base.name) update.name = d.name.trim();
    if ((d.area_id || null) !== (d.base.area_id || null)) update.area_id = d.area_id || null;
    return {patch, update};
  }

  dirty() {
    const c = this.changes();
    return !!c && (Object.keys(c.patch).length > 0 || Object.keys(c.update).length > 0);
  }

  draftError() {
    const s = this.draft?.settings;
    if (!s) return '';
    if (!this.draft.name.trim()) return 'Enter a name.';
    if (!/^\/\S*$/.test(s.dashboard.path)) return 'The dashboard path must start with /.';
    if (this.draft.pin && !/^\d{4,8}$/.test(this.draft.pin)) return 'The PIN must be 4 to 8 digits.';
    if (s.screen.schedule.some(st => !(st.seconds >= 1) || !(st.level >= 0 && st.level <= 100))) return 'Each step needs a level from 0 to 100 and at least 1 second.';
    return '';
  }

  async save() {
    const t = this.find(this.openId);
    const c = this.changes();
    if (!t || !c || !this.dirty() || this.draftError()) return;
    if (Object.keys(c.update).length) {
      if (!await this.act({type: 'kaptain/tablet/update', installation_id: t.installation_id, ...c.update})) return;
    }
    if (Object.keys(c.patch).length) {
      if (!await this.act({type: 'kaptain/tablet/configure', installation_ids: [t.installation_id], patch: c.patch})) return;
    }
    this.say('Saved. The tablet applies it as soon as it is connected.');
    // Saved edits become the new base; the next fleet update then refreshes the draft.
    this.draft.pin = '';
    this.draft.base = {name: this.draft.name.trim(), area_id: this.draft.area_id, settings: clone(this.draft.settings)};
    this.render();
  }

  // History bars ---------------------------------------------------------------------------
  async loadHistory(tablet) {
    if (nativeHistory()) return;  // HA's own history card fetches its data.
    const ids = [tablet.entities?.online, tablet.entities?.motion].filter(Boolean);
    if (!ids.length || !this._hass?.callWS) return;
    const at = Date.now();
    try {
      const result = await this._hass.callWS({
        type: 'history/history_during_period', start_time: new Date(at - 24 * 3600e3).toISOString(),
        entity_ids: ids, minimal_response: true, no_attributes: true, significant_changes_only: false,
      });
      this.history[tablet.installation_id] = {online: result[tablet.entities.online] || [], motion: result[tablet.entities.motion] || [], at};
    } catch (err) {
      this.history[tablet.installation_id] = {error: err.message || 'History unavailable', at};
    }
    this.renderSoon();
  }

  // Camera preview and snapshots use the integration's admin-only views through signed
  // URLs, so they work without a camera entity (camera Motion only). Watching
  // keeps the tablet's preview lease alive.
  async signed(path) {
    const result = await this._hass.callWS({type: 'auth/sign_path', path, expires: 3600});
    return result.path;
  }

  async startPreview(t) {
    try {
      this.preview = await this.signed(`/api/kaptain/camera/${t.installation_id}/stream`);
    } catch (err) {
      this.say(err.message || 'Could not start the preview.', true);
    }
    this.render();
  }

  stopPreview() {
    if (!this.preview) return;
    this.preview = null;
    const img = this.shadowRoot.querySelector?.('img.preview');
    if (img) img.src = '';
  }

  async snapshot(t) {
    const result = await this.action([t.installation_id], 'camera_snapshot', {}, 'Snapshot');
    if (result?.results?.[t.installation_id]?.result !== 'ok') return;
    try {
      // A new address per snapshot so the browser loads it again. The time is part of the
      // signed path: HA refuses a signed address with anything added to it.
      this.snapshotUrl = await this.signed(`/api/kaptain/camera/${t.installation_id}/snapshot?t=${Date.now()}`);
    } catch (err) {
      this.snapshotUrl = null;
    }
    this.render();
  }

  // Screen captures for the fleet cards. Remembers which tablets did not answer the last
  // capture, so their card says so instead of silently showing an old picture.
  async captureScreens(ids) {
    if (!ids.length) return;
    const at = new Date().toISOString();
    const result = await this.action(ids, 'capture_screen', {}, 'Capture screen');
    for (const [id, r] of Object.entries(result?.results || {})) {
      if (r.result === 'ok') delete this.captureFailed[id];
      else this.captureFailed[id] = {reason: r.error || r.result, at};
    }
    this.render();
  }

  // Fleet camera view ----------------------------------------------------------------------
  // Each card holds one live stream. Closing it (src = '') ends the stream; the server's
  // lease then runs out within seconds, so tablets also stop if the browser just closes.
  async setFleetView(view) {
    if (view === this.fleetView) return;
    if (view === 'camera') {
      const form = {cams: this.fleetCams};
      const ok = await this.dialog({
        title: 'Show live cameras',
        form: {choice: [
          ['all', 'Stream from every tablet', 'Tablets not set to Security stream for this view only. Their camera mode is not changed, and they stop within about 10 seconds after you switch back to Screen, open a tablet or leave this page, even if the browser closes.'],
          ['security', 'Only tablets already set to Security', 'Nothing changes on any tablet. The others show a placeholder.'],
        ], values: form},
        confirm: 'Show cameras',
      });
      if (!ok) return;
      this.fleetCams = form.cams;
    } else {
      this.stopCameras();
    }
    this.fleetView = view;
    this.render();
  }

  stopCameras() {
    for (const img of this._camImgs.values()) img.src = '';
    this._camImgs.clear();
  }

  camImg(t) {
    const id = t.installation_id;
    let img = this._camImgs.get(id);
    if (img) return img;
    img = el('img', {alt: `Camera of ${t.display_name}`});
    this._camImgs.set(id, img);
    const fleet = this.fleetCams === 'all' && !(t.settings.camera.enabled && t.settings.camera.security);
    this.signed(`/api/kaptain/camera/${id}/stream${fleet ? '?fleet=1' : ''}`)
      .then(url => { if (this._camImgs.get(id) === img) img.src = url; })
      .catch(() => {});
    return img;
  }

  // Remote control -------------------------------------------------------------------------
  // The Control tab's live view. The tablet streams its screen while the view is open: the
  // server holds a lease for it and ends it as soon as the view closes. Clicks, drags,
  // the mouse wheel and typing on the view go to the tablet, with positions as fractions
  // of its screen, so the view can be any size.
  remoteView(t) {
    const id = t.installation_id;
    if (this._remote?.id === id) return this._remote.view;
    this.stopRemote();
    const img = el('img', {alt: `Screen of ${t.display_name}`, draggable: 'false'});
    const view = el('div', {class: 'remote-view', tabindex: '0', role: 'application',
      'aria-label': `Live screen of ${t.display_name}. Click to tap, drag to swipe, use the mouse wheel to scroll and type to send keys. Escape is Back.`},
    el('div', {class: 'remote-wait'}, 'Connecting to the tablet…'), img);
    const remote = {id, img, view, down: false, timer: null, pending: null, wheel: 0, wheelAt: null, text: '', textTimer: null};
    this._remote = remote;
    const clamp = v => Math.min(1, Math.max(0, v));
    const point = e => {
      const r = img.getBoundingClientRect();
      return {x: clamp((e.clientX - r.left) / (r.width || 1)), y: clamp((e.clientY - r.top) / (r.height || 1))};
    };
    const inside = e => {
      const r = img.getBoundingClientRect();
      return r.width > 0 && e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom;
    };
    const send = event => {
      if ('x' in event) remote.sent = {x: event.x, y: event.y};
      return this.remoteInput(id, event);
    };
    view.addEventListener('pointerdown', e => {
      view.focus?.();
      if (e.button !== 0 || !inside(e)) return;
      e.preventDefault();
      view.setPointerCapture?.(e.pointerId);
      remote.down = true;
      send({input: 'down', ...point(e)});
    });
    view.addEventListener('pointermove', e => {
      if (!remote.down) return;
      // At most one step every 30 ms; the latest position wins.
      remote.pending = point(e);
      if (remote.timer) return;
      remote.timer = setTimeout(() => {
        remote.timer = null;
        if (remote.down && remote.pending) send({input: 'move', ...remote.pending});
      }, 30);
    });
    const end = kind => e => {
      if (!remote.down) return;
      remote.down = false;
      clearTimeout(remote.timer);
      remote.timer = null;
      const at = point(e);
      // A quick flick can end before any move was sent: send where the finger got to
      // first, or the tablet sees a tap in one place and nothing scrolls.
      const last = remote.sent;
      if (kind === 'up' && last && (last.x !== at.x || last.y !== at.y)) send({input: 'move', ...at});
      send({input: kind, ...at});
    };
    view.addEventListener('pointerup', end('up'));
    view.addEventListener('pointercancel', end('cancel'));
    view.addEventListener('wheel', e => {
      if (!inside(e)) return;
      e.preventDefault();
      // In wheel steps: about 100 pixels or 3 lines per notch.
      remote.wheel += e.deltaMode === 1 ? e.deltaY / 3 : e.deltaMode === 2 ? e.deltaY * 10 : e.deltaY / 100;
      remote.wheelAt = point(e);
      if (remote.wheelTimer) return;
      remote.wheelTimer = setTimeout(() => {
        remote.wheelTimer = null;
        const dy = Math.max(-20, Math.min(20, Math.round(remote.wheel * 10) / 10));
        remote.wheel = 0;
        if (dy) send({input: 'scroll', ...remote.wheelAt, dy});
      }, 50);
    }, {passive: false});
    view.addEventListener('keydown', e => {
      if (e.ctrlKey || e.metaKey || e.altKey) return;  // Leave browser shortcuts (and paste) alone.
      const key = REMOTE_KEYS[e.key];
      if (e.key.length === 1) {
        e.preventDefault();
        // Typed characters go together, so fast typing arrives in order and in few messages.
        remote.text += e.key;
        clearTimeout(remote.textTimer);
        remote.textTimer = setTimeout(() => this.flushRemoteText(), 80);
      } else if (key) {
        e.preventDefault();
        this.flushRemoteText();
        send({input: 'key', key});
      }
    });
    view.addEventListener('paste', e => {
      const pasted = e.clipboardData?.getData('text');
      if (!pasted) return;
      e.preventDefault();
      this.flushRemoteText();
      send({input: 'text', text: pasted.slice(0, 500)});
    });
    this.signed(`/api/kaptain/screen/${id}/stream`)
      .then(url => { if (this._remote === remote) img.src = url; })
      .catch(err => { if (this._remote === remote) { this.say(err.message || 'Could not open the live screen.', true); this.renderSoon(); } });
    return view;
  }

  flushRemoteText() {
    const remote = this._remote;
    if (!remote?.text) return;
    clearTimeout(remote.textTimer);
    const text = remote.text;
    remote.text = '';
    this.remoteInput(remote.id, {input: 'text', text});
  }

  remoteInput(id, event) {
    return this._hass.callWS({type: 'kaptain/tablet/input', installation_id: id, event}).catch(err => {
      // Said once, not for every pointer step that follows.
      if (this._remote?.id !== id || this._remote.failed) return;
      this._remote.failed = true;
      this.say(err.code === 'not_controlling' ? 'The live screen ended. Turn Control mode off and on again.' : (err.message || 'The tablet did not take that.'), true);
      this.renderSoon();
    });
  }

  stopRemote() {
    const remote = this._remote;
    if (!remote) return;
    this._remote = null;
    for (const timer of [remote.timer, remote.wheelTimer, remote.textTimer]) clearTimeout(timer);
    if (remote.down) this.remoteInput(remote.id, {input: 'cancel', x: 0, y: 0});
    remote.img.src = '';
  }

  // Bulk ---------------------------------------------------------------------------------
  selectedTablets() {
    return [...this.selected].map(id => this.find(id)).filter(Boolean);
  }

  async bulk(kind) {
    const ids = [...this.selected];
    if (!ids.length) return;
    const n = plural(ids.length, 'tablet');
    const targets = this.selectedTablets().map(t => t.display_name);
    if (kind === 'show_page' || kind === 'set_dashboard') {
      const show = kind === 'show_page';
      const form = {path: '/'};
      const ok = await this.dialog({
        title: show ? 'Show a page now' : 'Change the dashboard',
        text: show
          ? 'The tablets that are online open this page now. Their dashboard setting does not change.'
          : 'Saved as these tablets’ dashboard: they show it from now on. Offline tablets switch when they reconnect.',
        targets, form: {path: true, values: form}, confirm: show ? 'Show page' : 'Save dashboard',
      });
      if (!ok || !/^\/\S*$/.test(form.path)) return;
      if (show) await this.action(ids, 'navigate', {path: form.path}, 'Show page');
      else await this.act({type: 'kaptain/tablet/configure', installation_ids: ids, patch: {dashboard: {path: form.path}}}, `Dashboard saved for ${n}.`);
    } else if (kind === 'kiosk') {
      const form = {mode: 'locked'};
      const ok = await this.dialog({
        title: 'Change the kiosk mode',
        text: 'Off: a normal app. Home app: Kaptain is the Home screen. Locked: the tablet stays in Kaptain. Saved for these tablets; offline tablets switch when they reconnect.',
        targets, form: {mode: true, values: form}, confirm: 'Save kiosk mode',
      });
      if (ok) await this.act({type: 'kaptain/tablet/configure', installation_ids: ids, patch: {kiosk: {mode: form.mode}}}, `Kiosk mode saved for ${n}.`);
    } else if (kind === 'install_app') {
      await this.installApp(null, ids);
    } else if (kind === 'copy') {
      const sources = this.tablets.filter(t => t.status === 'adopted');
      const form = {source: (sources.find(t => !this.selected.has(t.installation_id)) || sources[0])?.installation_id};
      const ok = await this.dialog({
        title: 'Copy settings from another tablet',
        text: 'Replaces the dashboard, screen, motion, kiosk, camera and voice settings of the selected tablets with those of the tablet you pick. Names, areas and PINs stay as they are. If the tablet you pick is selected too, it is left unchanged.',
        targets, form: {source: sources, values: form}, confirm: 'Copy settings',
      });
      const source = ok && this.find(form.source);
      if (!source) return;
      const patch = clone(source.settings);
      delete patch.kiosk.has_pin;
      const others = ids.filter(id => id !== source.installation_id);
      if (others.length) await this.act({type: 'kaptain/tablet/configure', installation_ids: others, patch}, `Copied settings from ${source.display_name} to ${plural(others.length, 'tablet')}.`);
      else this.say(`Nothing copied: ${source.display_name} is the only tablet selected.`, true);
    } else {
      const verbs = {reload: 'Reload', wake: 'Wake screen', screen_off: 'Screen off', capture_screen: 'Capture screen'};
      await this.action(ids, kind, {}, verbs[kind] || kind);
    }
  }

  // Rendering ------------------------------------------------------------------------------
  render() {
    hideTip();  // Any re-render hides the help tooltip.
    const tablet = this.openId ? this.find(this.openId) : null;
    const dirty = tablet && this.dirty();
    const adopted = tablet && tablet.status === 'adopted';
    const actions = adopted ? [
      dirty ? btn('Discard', () => { this.resetDraft(tablet); this.render(); }, {look: 'text'}) : null,
      btn(this.busy ? 'Saving…' : 'Save', () => this.save(), {look: 'primary', id: 'save', disabled: this.busy || !dirty || !!this.draftError()}),
    ].filter(Boolean) : null;
    // HA's header (the kit's page()). A tablet's page shows a Back arrow before its name.
    // TODO(kit): use page()'s own back option once the kit has one.
    const tabRow = adopted ? tabs({label: 'Settings', value: this.tab, tabs: TABS.map(([id, label]) => ({id, label})),
      onChange: id => { if (id !== 'camera') this.stopPreview(); if (id !== 'control') { this.stopRemote(); this.controlOn = false; } this.tab = id; this.render(); this.toTop(); }}) : null;
    const error = tablet && dirty ? this.draftError() : '';
    const status = error ? el('div', {class: 'status error', role: 'status'}, error)
      : this.message.text ? el('div', {class: `status${this.message.error ? ' error' : ''}`, role: 'status'}, this.message.text) : null;
    const body = !this.tablets ? null : tablet ? this.renderTablet(tablet) : this.renderFleet();
    this._deferred = false;
    // HA's header (the kit's page()): a tablet's page has a Back arrow, the fleet page the
    // sidebar button. The scroller lives inside the header element, so it is built once
    // and refreshed on every render, which keeps the scroll position.
    const opts = {title: tablet ? tablet.display_name : 'Kiosk Kaptain', hass: this._hass, narrow: !!this._narrow,
      back: tablet ? () => this.close() : null, tabs: tabRow, actions};
    const content = el('main', {}, status, body);
    const overlay = [this.renderOverlay()].flat().filter(Boolean);
    if (!this._page) {
      this._page = page(opts, content);
      this._overlays = el('div', {class: 'overlays'});
      this.shadowRoot.replaceChildren(el('style', {}, kitCss + css), this._page, this._overlays);
    } else this._page.refresh(opts, content);
    this._overlays.replaceChildren(...overlay);
  }

  renderFleet() {
    const pending = this.tablets.filter(t => t.status === 'pending');
    const adopted = this.tablets.filter(t => t.status === 'adopted');
    const rejected = this.tablets.filter(t => t.status === 'rejected');
    const cards = [];

    if (pending.length) {
      cards.push(el('section', {class: 'card'},
        el('div', {class: 'head'}, el('div', {class: 'icon warn'}, svg(ICONS.pending)),
          el('div', {}, el('h2', {}, hl('Waiting for adoption', 'These tablets signed in with the Kiosk Kaptain app. Adopt one to manage it from here.')))),
        pending.map(t => el('div', {class: 'row'},
          this.avatar(t),
          el('div', {class: 'grow'}, el('div', {class: 'title'}, t.display_name),
            el('div', {class: 'sub'}, [deviceLine(t), t.user_name ? `signed in as ${t.user_name}` : null].filter(Boolean).join(' · ')),
            el('div', {class: 'chips'}, this.onlineChip(t), el('span', {class: 'chip'}, `first seen ${ago(t.first_seen)}`))),
          el('div', {class: 'actions-inline'},
            btn('Reject', () => this.reject(t), {look: 'text', disabled: this.busy}),
            btn('Adopt', () => this.adopt(t), {look: 'primary', disabled: this.busy}))))));
    }

    if (adopted.length) {
      const online = adopted.filter(t => t.online).length;
      const groups = new Map();
      for (const t of [...adopted].sort((a, b) => a.display_name.localeCompare(b.display_name))) {
        const key = this.areaName(t.area_id) || '';
        if (!groups.has(key)) groups.set(key, []);
        groups.get(key).push(t);
      }
      const keys = [...groups.keys()].sort((a, b) => (a === '') - (b === '') || a.localeCompare(b));
      const allSelected = adopted.every(t => this.selected.has(t.installation_id));
      const onlineIds = adopted.filter(t => t.online).map(t => t.installation_id);
      cards.push(el('section', {class: 'card'},
        el('div', {class: 'head'}, el('div', {class: 'icon'}, svg(ICONS.tablet)),
          el('div', {class: 'grow'}, el('h2', {}, 'Tablets'),
            el('p', {}, `${plural(adopted.length, 'tablet')} · ${online} online`)),
          el('div', {class: 'actions-inline'},
            toggleGroup({label: 'Card preview', value: this.fleetView, onChange: v => this.setFleetView(v),
              options: [{value: 'screen', label: 'Screen', icon: ICONS.capture}, {value: 'camera', label: 'Camera', icon: ICONS.camera}]}),
            this.fleetView === 'screen' ? btn('Capture all', () => this.captureScreens(onlineIds), {icon: ICONS.capture,
              disabled: this.busy || !onlineIds.length, ariaLabel: 'Capture all: take a screen capture of every online tablet now'}) : null,
            (() => {
              const pickAll = on => { adopted.forEach(t => on ? this.selected.add(t.installation_id) : this.selected.delete(t.installation_id)); this.render(); };
              const some = adopted.some(t => this.selected.has(t.installation_id));
              return el('span', {class: 'allpick', onclick: () => pickAll(!allSelected)},
                checkbox({checked: allSelected, mixed: some && !allSelected, label: 'Select all tablets', onChange: () => pickAll(!allSelected)}), 'All');
            })()))));
      for (const key of keys) {
        if (keys.length > 1 || key) cards.push(el('div', {class: 'agroup'}, key || 'No area'));
        cards.push(el('div', {class: 'tgrid'}, groups.get(key).map(t => this.tabletCard(t))));
      }
    }

    if (!pending.length && !adopted.length) {
      cards.push(el('section', {class: 'card'},
        el('div', {class: 'head'}, el('div', {class: 'icon'}, svg(ICONS.tablet)),
          el('div', {}, el('h2', {}, 'No tablets yet'),
            el('p', {}, 'Tablets appear here as soon as they sign in with the Kiosk Kaptain app.')))));
    }

    cards.push(this.appsCard(adopted));
    cards.push(this.renderSetup(!pending.length && !adopted.length));

    if (rejected.length) {
      const toggle = () => { this.showRejected = !this.showRejected; this.render(); };
      cards.push(el('section', {class: 'card'},
        el('div', {class: 'head clickable', role: 'button', tabindex: '0', 'aria-expanded': String(this.showRejected),
          onclick: toggle, onkeydown: e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggle(); } }},
        el('div', {class: 'icon muted'}, svg(ICONS.block)),
        el('div', {class: 'grow'}, el('h2', {}, hl(`Rejected (${rejected.length})`,
          'Blocked tablets. They are not managed and are not added back on their own.'))),
        svg(this.showRejected ? ICONS.up : ICONS.down, 'chev')),
        this.showRejected ? rejected.map(t => el('div', {class: 'row'},
          this.avatar(t),
          el('div', {class: 'grow'}, el('div', {class: 'title'}, t.display_name), el('div', {class: 'sub'}, deviceLine(t))),
          el('div', {class: 'actions-inline'},
            btn('Forget', () => this.remove(t), {look: 'text', disabled: this.busy}),
            btn('Allow again', () => this.adopt(t), {disabled: this.busy})))) : null));
    }

    if (this.selected.size) cards.push(this.renderBulkBar());
    return cards;
  }

  renderBulkBar() {
    const b = (icon, label, kind, tip, disabled = false) => btn(label, () => this.bulk(kind),
      {icon: ICONS[icon], disabled: this.busy || disabled, tip, ariaLabel: `${label}: ${tip}`});
    const names = this.selectedTablets().map(t => t.display_name);
    const adopted = this.tablets.filter(t => t.status === 'adopted').length;
    return el('div', {class: 'bulk', role: 'toolbar', 'aria-label': 'Actions for selected tablets'},
      el('div', {class: 'who'},
        el('div', {class: 'grow'}, el('div', {class: 'count'}, `${plural(this.selected.size, 'tablet')} selected`),
          el('div', {class: 'names'}, names.join(', '))),
        ibtn(ICONS.close, 'Clear selection', () => { this.selected.clear(); this.render(); })),
      el('h3', {}, hl('Do now', 'Runs once on the selected tablets that are online. Nothing is saved.')),
      el('div', {class: 'grid'},
        b('reload', 'Reload', 'reload', 'Reload the page each tablet shows'),
        b('wake', 'Wake screen', 'wake', 'Turn the screen on and restart the brightness schedule'),
        b('power', 'Screen off', 'screen_off', 'Turn the screen off until touch, motion or wake'),
        b('capture', 'Capture screen', 'capture_screen', 'Take a picture of what each tablet shows'),
        b('open', 'Show a page', 'show_page', 'Open a page now, without changing the dashboard setting'),
        b('apk', 'Install app', 'install_app', 'Install an app from Apps over Wi-Fi')),
      el('h3', {}, hl('Change settings', 'Saved for the selected tablets; offline ones catch up when they reconnect. You confirm first.')),
      el('div', {class: 'grid'},
        b('dashboard', 'Dashboard', 'set_dashboard', 'Choose the page these tablets show'),
        b('lock', 'Kiosk mode', 'kiosk', 'Off, Home app or Locked'),
        b('copy', 'Copy from tablet', 'copy', 'Copy all settings from another tablet', adopted < 2)));
  }

  renderSetup(open) {
    const origin = typeof window !== 'undefined' ? window.location.origin : '';
    const steps = 'Install the Kiosk Kaptain app on the tablet, enter this address, and sign in with a Home Assistant user. A separate non-admin user per tablet is recommended.';
    if (!open) {
      return el('section', {class: 'card'},
        el('div', {class: 'head'}, el('div', {class: 'icon muted'}, svg(ICONS.plus)),
          el('div', {class: 'grow'}, el('h2', {}, hl('Add a tablet', steps)),
            el('p', {}, 'Address for the app: ', el('code', {}, origin))),
          el('div', {class: 'actions-inline'}, this.qrButton())));
    }
    return el('section', {class: 'card'},
      el('div', {class: 'head'}, el('div', {class: 'icon muted'}, svg(ICONS.plus)),
        el('div', {}, el('h2', {}, 'Add a tablet'), el('p', {}, 'Three steps on the tablet:'))),
      el('ol', {class: 'steps'},
        el('li', {}, 'Install the Kiosk Kaptain app.'),
        el('li', {}, 'Enter this Home Assistant’s address: ', el('code', {}, origin)),
        el('li', {}, 'Sign in with a Home Assistant user. A separate non-admin user per tablet is recommended.')),
      el('p', {class: 'hint'}, 'Or set up a factory-reset tablet with no cable: ', this.qrButton()));
  }

  qrButton() {
    return btn('Set up with a QR code', () => this.qrSetup(), {icon: ICONS.qr, disabled: this.busy,
      tip: 'For a factory-reset tablet: it joins Wi-Fi, downloads Kiosk Kaptain from Home Assistant and makes it Device Owner',
      ariaLabel: 'Set up with a QR code: a factory-reset tablet joins Wi-Fi, downloads Kiosk Kaptain from Home Assistant and makes it Device Owner'});
  }

  // Apps: APKs kept in Home Assistant, installed on tablets over Wi-Fi ---------------------
  async loadApps() {
    this.apps = {...(this.apps || {}), loading: true};
    try {
      const result = await this._hass.callWS({type: 'kaptain/apps'});
      this.apps = {items: result?.apps || [], bundled: result?.bundled || null, loaded: true};
    } catch (err) {
      this.apps = {items: [], error: err.message || 'Could not load the apps.', loaded: true};
    }
    this.render();
  }

  // The Kiosk Kaptain APK this integration goes with, when a tablet runs an older app.
  updateFor(t) {
    const b = this.apps?.bundled;
    return !!(b?.file && t.status === 'adopted' && t.app_version && versionCmp(t.app_version, b.version) < 0);
  }

  async fetchBundled() {
    const result = await this.act({type: 'kaptain/apps/fetch'});
    if (result) this.apps = {items: result.apps, bundled: result.bundled, loaded: true};
    if (result?.bundled?.state === 'failed') this.say(result.bundled.error, true);
    this.render();
  }

  bundledRow() {
    const b = this.apps?.bundled;
    if (!b) return null;
    const outdated = this.tablets.filter(t => this.updateFor(t));
    const text = b.state === 'ready' ? `Ready to install${outdated.length ? `: ${outdated.length === 1 ? '1 tablet runs' : `${outdated.length} tablets run`} an older app` : '. Every tablet runs it or newer.'}`
      : b.state === 'downloading' || b.state === 'checking' ? 'Downloading from GitHub…'
      : b.state === 'missing' ? 'Removed from Apps.' : b.error || 'Not downloaded.';
    const app = (this.apps.items || []).find(a => a.file === b.file);
    return el('div', {class: 'row'},
      el('div', {class: 'grow'}, el('div', {class: 'title'}, hl(`Kiosk Kaptain ${b.version}`,
        'The app this version of the integration goes with. Home Assistant downloads it from the integration’s GitHub release by itself.')),
        el('div', {class: 'sub'}, text)),
      el('div', {class: 'actions-inline'},
        b.state === 'ready' ? (outdated.length ? btn(`Update ${outdated.length === 1 ? 'tablet' : `all ${outdated.length}`}`,
          () => this.installApp(app, outdated.map(t => t.installation_id)), {look: 'primary', disabled: this.busy || !app}) : null)
          : btn('Download', () => this.fetchBundled(), {disabled: this.busy || b.state === 'downloading'})));
  }

  appsCard(adopted) {
    if (!this.apps) this.loadApps();
    const apps = this.apps || {};
    const items = (apps.items || []).filter(a => a.file !== apps.bundled?.file);
    return el('section', {class: 'card'},
      el('div', {class: 'head'}, el('div', {class: 'icon muted'}, svg(ICONS.apk)),
        el('div', {class: 'grow'}, el('h2', {}, hl('Apps', 'Android apps (.apk) kept in Home Assistant. Tablets download and install them over Wi-Fi: without asking where Kiosk Kaptain is Device Owner (it can update itself this way), otherwise the tablet asks to confirm. Files copied into /config/kaptain_apps are listed too.')),
          el('p', {}, apps.error || (!apps.loaded ? 'Loading…' : (apps.items || []).length ? plural(apps.items.length, 'app') : 'No apps yet. Upload an APK to install it on tablets.'))),
        el('div', {class: 'actions-inline'}, btn('Upload APK', () => this.pickApk(), {icon: ICONS.plus, disabled: this.busy}))),
      this.bundledRow(),
      items.map(a => el('div', {class: 'row'},
        el('div', {class: 'grow'}, el('div', {class: 'title'}, appLabel(a)),
          el('div', {class: 'sub'}, a.error ? `${a.file}: ${a.error}` : [a.file, a.version_code != null ? `version code ${a.version_code}` : null, megabytes(a.size)].filter(Boolean).join(' · '))),
        el('div', {class: 'actions-inline'},
          a.error ? null : btn('Install…', () => this.installApp(a), {disabled: this.busy || !adopted.length}),
          ibtn(ICONS.remove, `Remove ${a.file}`, () => this.removeApp(a), {disabled: this.busy})))));
  }

  pickApk() {
    const input = document.createElement('input');
    input.type = 'file';
    input.accept = '.apk,application/vnd.android.package-archive';
    input.addEventListener('change', () => { if (input.files?.[0]) this.uploadApk(input.files[0]); });
    input.click();
  }

  async uploadApk(file) {
    this.busy = true;
    this.say(`Uploading ${file.name}…`);
    this.render();
    try {
      const response = await this._hass.fetchWithAuth('/api/kaptain/apps', {method: 'POST', body: file,
        headers: {'Content-Type': 'application/octet-stream'}});
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(result.message || `Upload failed (${response.status})`);
      this.say(`Uploaded ${appLabel(result)}.`);
    } catch (err) {
      this.say(err.message || 'Upload failed.', true);
    } finally {
      this.busy = false;
    }
    await this.loadApps();
  }

  async removeApp(a) {
    const ok = await this.dialog({title: `Remove ${appLabel(a)}?`, text: `Deletes ${a.file} from Home Assistant. Tablets keep what they installed.`,
      confirm: 'Remove', danger: true});
    if (!ok) return;
    const result = await this.act({type: 'kaptain/apps/remove', file: a.file}, `Removed ${a.file}.`);
    if (result) this.apps = {items: result.apps, bundled: result.bundled ?? this.apps?.bundled, loaded: true};
    this.render();
  }

  // Install an app on tablets: the selected ones (or ids), else every adopted tablet.
  async installApp(app, ids) {
    if (!this.apps?.loaded) await this.loadApps();
    const choices = (this.apps.items || []).filter(a => !a.error);
    if (!choices.length) { this.say('Upload an APK under Apps first.', true); this.render(); return; }
    const adopted = this.tablets.filter(t => t.status === 'adopted');
    ids = ids || (this.selected.size ? [...this.selected] : adopted.map(t => t.installation_id));
    const form = {apk: (app || choices[0]).file};
    const ok = await this.dialog({
      title: 'Install an app',
      text: 'Each online tablet downloads it from Home Assistant and installs it. Where Kiosk Kaptain is Device Owner this needs nobody at the tablet; otherwise the tablet asks to confirm. Updating Kiosk Kaptain itself restarts it.',
      targets: ids.map(id => this.find(id)?.display_name).filter(Boolean),
      form: {apk: choices, values: form}, confirm: 'Install',
    });
    if (!ok) return;
    const file = form.apk;
    await this.act({type: 'kaptain/apps/install', file, installation_ids: ids}, r => {
      const results = Object.values(r.results);
      const started = results.filter(x => x.result === 'ok').length;
      const reasons = [...new Set(results.filter(x => x.result !== 'ok').map(x => x.error || x.result))];
      return reasons.length ? `Install started on ${plural(started, 'tablet')}; not on ${results.length - started} (${reasons.join(', ')}).`
        : `Install started on ${plural(started, 'tablet')}. Their cards show how it goes.`;
    });
  }

  // Android's own QR setup for a factory-reset tablet ----------------------------------------
  async qrSetup() {
    if (!this.apps?.loaded) await this.loadApps();
    const kaptain = (this.apps.items || []).filter(a => a.package === KAPTAIN_PACKAGE);
    if (!kaptain.length) {
      this.say('Upload the Kiosk Kaptain app (APK) under Apps first: the new tablet downloads it from Home Assistant.', true);
      this.render();
      return;
    }
    const origin = typeof window !== 'undefined' ? window.location.origin : '';
    const form = {apk: kaptain[kaptain.length - 1].file, url: origin, ssid: '', password: '', security: 'WPA'};
    const ok = await this.dialog({
      title: 'Set up a tablet with a QR code',
      text: 'The tablet joins this Wi-Fi, downloads Kiosk Kaptain from this address and makes it Device Owner. The Wi-Fi password goes only into the QR code; Home Assistant does not keep it. Leave the network empty if the tablet is already connected.',
      form: {apk: kaptain, url: true, wifi: true, values: form}, confirm: 'Show QR code',
    });
    if (!ok) return;
    const payload = {type: 'kaptain/apps/provisioning', file: form.apk, base_url: form.url.trim().replace(/\/+$/, '')};
    if (form.ssid.trim()) payload.wifi = {ssid: form.ssid.trim(), password: form.password, security: form.security};
    const result = await this.act(payload);
    if (!result?.payload) return;
    await this.dialog({
      title: 'Scan this on the new tablet',
      body: el('div', {class: 'qrbox'}, qrSvg(result.payload)),
      text: 'On a factory-reset tablet, tap the same spot of the first setup screen six times to open the QR reader, then scan this code. Android 7 and 8 first download a QR reader, so they need a Wi-Fi connection for that step. Then sign in to Home Assistant on the tablet and adopt it here. The code works for 24 hours and holds the Wi-Fi password: don’t share it.',
      confirm: 'Done', cancel: false,
    });
  }

  avatar(t) {
    return el('div', {class: 'avatar'}, svg(ICONS.tablet),
      el('span', {class: `dot${t.online ? ' on' : ''}`, title: t.online ? 'Online' : 'Offline'}));
  }

  onlineChip(t) {
    return el('span', {class: `chip${t.online ? ' on' : ''}`}, t.online ? 'Online' : `Offline · seen ${ago(t.last_seen)}`);
  }

  statusChips(t) {
    const s = t.state || {};
    return [
      this.onlineChip(t),
      t.in_sync === false ? el('span', {class: 'chip warn', title: 'The tablet has not applied the latest settings yet'}, 'Settings pending') : null,
      s.battery ? el('span', {class: `chip${s.battery.level <= 15 && !s.battery.charging ? ' warn' : ''}`},
        `${s.battery.level}%${s.battery.charging ? ' · charging' : ''}`) : null,
      s.screen ? el('span', {class: 'chip'}, s.screen.on ? `Screen ${s.screen.level}%` : 'Screen off') : null,
      s.screen?.on && s.screen.screensaver ? el('span', {class: 'chip'}, 'Screensaver') : null,
      t.motion ? el('span', {class: 'chip warn'}, 'Motion') : null,
      t.streaming ? el('span', {class: 'chip info'}, 'Camera streaming') : null,
      t.remote ? el('span', {class: 'chip info'}, 'Remote control') : null,
      this.updateFor(t) && !['downloading', 'installing', 'waiting'].includes(s.install?.state)
        ? el('span', {class: 'chip info', title: `App ${t.app_version} → ${this.apps.bundled.version}`}, 'Update available') : null,
      INSTALL_STATES[s.install?.state] ? el('span', {class: `chip ${INSTALL_STATES[s.install.state][0]}`,
        title: [s.install.package, s.install.error].filter(Boolean).join(': ')}, INSTALL_STATES[s.install.state][1]) : null,
    ];
  }

  captureUrl(t) {
    const pic = t.entities?.screen_capture && this._hass?.states?.[t.entities.screen_capture]?.attributes?.entity_picture;
    return pic && t.screen_captured_at ? `${pic}${pic.includes('?') ? '&' : '?'}at=${encodeURIComponent(t.screen_captured_at)}` : null;
  }

  cameraThumb(t, go) {
    const cam = t.settings.camera;
    const security = cam.enabled && cam.security;
    const state = t.state?.camera?.state;
    const why = !t.online ? `Offline · seen ${ago(t.last_seen)}`
      : this.fleetCams === 'security' && !security ? 'Not set to Security'
        : state === 'permission_required' ? 'Camera permission needed on the tablet'
          : state === 'unavailable' ? 'No usable camera' : null;
    if (why) {
      const old = this._camImgs.get(t.installation_id);
      if (old) { old.src = ''; this._camImgs.delete(t.installation_id); }
    }
    return [
      el('div', {class: 'thumb', onclick: go},
        why ? el('div', {class: 'ph'}, svg(ICONS.camera), el('div', {}, why)) : this.camImg(t)),
      el('div', {class: 'when'}, why ? 'No live camera'
        : [el('span', {class: 'live'}, '● Live'), security ? ' · Security' : ' · streaming for this view']),
    ];
  }

  tabletCard(t) {
    const go = () => this.open(t);
    const id = t.installation_id;
    const url = this.captureUrl(t);
    const failed = this.captureFailed[id];
    const failedLater = failed && (!t.screen_captured_at || new Date(failed.at) > new Date(t.screen_captured_at));
    const reasons = {offline: 'Offline', timeout: 'Did not respond', failed: 'Capture failed', unsupported: 'Not supported'};
    let placeholder = null;
    if (failedLater) {
      placeholder = el('div', {class: 'ph bad'}, svg(ICONS.block),
        el('div', {}, `${reasons[failed.reason] || failed.reason} at ${clock(failed.at)}`),
        url ? el('div', {}, 'Showing the previous capture') : null);
    } else if (!url) {
      placeholder = el('div', {class: 'ph'}, svg(ICONS.tablet),
        el('div', {}, t.online ? 'No capture yet' : `Offline · seen ${ago(t.last_seen)}`));
    }
    return el('section', {class: 'card tcard'},
      el('div', {class: 'top'},
        checkbox({checked: this.selected.has(id), label: `Select ${t.display_name}`,
          onChange: on => { on ? this.selected.add(id) : this.selected.delete(id); this.render(); }}),
        el('div', {class: 'title', role: 'button', tabindex: '0', onclick: go,
          onkeydown: e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go(); } }}, t.display_name),
        ibtn(ICONS.capture, `Capture the screen of ${t.display_name} now`, () => this.captureScreens([id]), {disabled: this.busy || !t.online}),
        ibtn(ICONS.chevron, `Open ${t.display_name}`, go)),
      this.fleetView === 'camera' ? this.cameraThumb(t, go) : [
        el('div', {class: `thumb${failedLater && url ? ' stale' : ''}`, onclick: go},
          url ? el('img', {alt: `Screen of ${t.display_name}`, src: url, loading: 'lazy'}) : null, placeholder),
        el('div', {class: 'when'}, t.screen_captured_at
          ? `Captured ${clock(t.screen_captured_at)} · ${ago(t.screen_captured_at)}` : 'Not captured yet')],
      el('div', {class: 'chips'}, this.statusChips(t)));
  }

  // Tablet detail -------------------------------------------------------------------------
  renderTablet(t) {
    if (t.status !== 'adopted') return this.renderNotAdopted(t);
    const tabs = {overview: this.tabOverview, control: this.tabControl, dashboard: this.tabDashboard, screen: this.tabScreen, kiosk: this.tabKiosk, camera: this.tabCamera, voice: this.tabVoice};
    return (tabs[this.tab] || tabs.overview).call(this, t);
  }

  renderNotAdopted(t) {
    return [el('section', {class: 'card'},
      el('div', {class: 'head'}, this.avatar(t), el('div', {class: 'grow'}, el('h2', {}, t.status === 'pending' ? 'Waiting for adoption' : 'Rejected'),
        el('p', {}, deviceLine(t)))),
      el('div', {class: 'zone'},
        btn(t.status === 'pending' ? 'Adopt' : 'Allow again', () => this.adopt(t), {look: 'primary'}),
        btn('Remove', () => this.remove(t), {look: 'danger'})))];
  }

  // Control: the tablet's screen live, and remote taps, swipes, scrolling and typing on it.
  tabControl(t) {
    const supported = !!t.state?.remote?.supported;
    const can = t.online && supported;
    const on = !!this.controlOn && can;
    if (!on) this.stopRemote();
    const id = [t.installation_id];
    const key = k => () => this.remoteInput(t.installation_id, {input: 'key', key: k});
    const typed = {text: ''};
    const sendTyped = () => {
      if (!typed.text) return;
      this.remoteInput(t.installation_id, {input: 'text', text: typed.text.slice(0, 500)});
    };
    const why = !t.online ? `The tablet is offline (last seen ${ago(t.last_seen)}).`
      : !supported ? 'Needs the Kiosk Kaptain app 0.17.0 or later on the tablet.' : null;
    return el('section', {class: 'card'},
      el('div', {class: 'head'}, el('div', {class: 'grow'},
        el('h2', {}, hl('Remote control', 'Only for administrators, only here. While Control mode is on, the tablet streams what the Kiosk Kaptain app shows and shows “Remote control from Home Assistant” at the top of its screen. Other apps and Android’s own dialogs are not shown or controlled. Turning it off, leaving this tab or closing the page ends it at once.')),
        el('p', {}, why || 'See the tablet’s screen live and use it from here: click to tap, drag to swipe or scroll, use the mouse wheel, and type while the screen has focus (Escape is Back).'))),
      el('div', {class: 'zone'}, switchRow(this._hass, 'Control mode', 'Control mode', on,
        v => { this.controlOn = v; this.say(''); this.render(); }, {disabled: !can})),
      on ? [
        el('div', {class: 'toolbar'},
          btn('Back', key('back'), {icon: ICONS.back}),
          btn('Reload', () => this.action(id, 'reload', {}, 'Reload'), {icon: ICONS.reload, disabled: this.busy}),
          btn('Dashboard', () => this.action(id, 'navigate', {path: t.settings.dashboard.path || '/'}, 'Show dashboard'),
            {icon: ICONS.dashboard, disabled: this.busy})),
        this.remoteView(t),
        el('div', {class: 'type-row'},
          textField({ariaLabel: 'Text to type on the tablet', placeholder: 'Type on the tablet (into the field that has focus there)', maxlength: 500,
            onInput: v => { typed.text = v; }}),
          btn('Send text', sendTyped),
          btn('Enter', key('enter'), {look: 'text'}),
          btn('Delete', key('backspace'), {look: 'text', ariaLabel: 'Backspace'})),
      ] : null);
  }

  tabOverview(t) {
    const s = t.state || {};
    const id = [t.installation_id];
    const kiosk = s.kiosk || {};
    const camera = s.camera || {};
    const shot = t.entities?.screen_capture && this._hass.states?.[t.entities.screen_capture]?.attributes?.entity_picture;
    const left = [
      el('section', {class: 'card'},
        el('div', {class: 'head'}, this.avatar(t), el('div', {class: 'grow'},
          el('h2', {}, t.online ? 'Online' : 'Offline'),
          el('p', {}, t.online ? `Showing ${s.page || 'the dashboard'}` : `Last seen ${ago(t.last_seen)}.`),
          el('div', {class: 'chips'}, this.statusChips(t)))),
        el('div', {class: 'toolbar'},
          btn('Reload', () => this.action(id, 'reload', {}, 'Reload'), {disabled: this.busy || !t.online}),
          btn('Wake screen', () => this.action(id, 'wake', {}, 'Wake'), {disabled: this.busy || !t.online}),
          btn('Screen off', () => this.action(id, 'screen_off', {}, 'Screen off'), {disabled: this.busy || !t.online}),
          btn('Capture screen', () => this.action(id, 'capture_screen', {}, 'Capture'), {disabled: this.busy || !t.online}),
          btn('Remote control', () => this.open(t, 'control'), {icon: ICONS.remote, disabled: !t.online})),
        el('dl', {class: 'facts'},
          el('dt', {}, 'Settings'), el('dd', {}, t.in_sync === true ? `Applied (revision ${t.revision})` : t.in_sync === false
            ? `Pending: tablet has revision ${t.applied_revision}, latest is ${t.revision}` : 'Not reported yet'),
          el('dt', {}, 'Kiosk'), el('dd', {}, (KIOSK_STATES[kiosk.state] || kiosk.state || '—') +
            (kiosk.device_owner ? ' · Device Owner' : '') + (kiosk.navigation_hidden ? ' · navigation hidden' : '')),
          el('dt', {}, 'Camera'), el('dd', {}, (CAMERA_STATES[camera.state] || camera.state || 'Off') + (camera.streaming ? ` · streaming ${camera.fps || 0} fps` : '')))),
    ];
    const right = [
      shot ? el('section', {class: 'card'},
        el('div', {class: 'head'}, el('div', {class: 'grow'}, el('h2', {}, 'Screen capture'),
          el('p', {}, t.screen_captured_at ? `Captured ${ago(t.screen_captured_at)}` : 'No capture yet.'))),
        t.screen_captured_at ? el('img', {class: 'shot', alt: `Screen of ${t.display_name}`, src: shot}) : null) : null,
      this.renderHistory(t),
    ];
    left.push(
      el('section', {class: 'card'},
        el('div', {class: 'head'}, el('div', {class: 'grow'}, el('h2', {}, 'Details'))),
        el('dl', {class: 'facts'},
          el('dt', {}, 'Signed in as'), el('dd', {}, t.user_name || 'Unknown user'),
          el('dt', {}, 'Device'), el('dd', {}, [t.manufacturer, t.model].filter(Boolean).join(' ') || '—'),
          el('dt', {}, 'Android'), el('dd', {}, t.android_version ? `${t.android_version}${t.sdk ? ` (API ${t.sdk})` : ''}` : '—'),
          el('dt', {}, 'App version'), el('dd', {}, t.app_version || '—'),
          el('dt', {}, 'First seen'), el('dd', {}, ago(t.first_seen)),
          el('dt', {}, 'Installation'), el('dd', {}, t.installation_id)),
        el('div', {class: 'zone'},
          t.device_id ? btn('Device page', () => this.navigate(`/config/devices/device/${t.device_id}`), {icon: ICONS.open}) : null)),
      el('section', {class: 'card'},
        el('div', {class: 'zone'},
          el('div', {class: 'grow'}, el('div', {class: 'title'}, hl('Reject',
            'Stop managing this tablet and block it from being adopted again by itself.'))),
          btn('Reject', () => this.reject(t), {look: 'danger', disabled: this.busy})),
        el('div', {class: 'zone'},
          el('div', {class: 'grow'}, el('div', {class: 'title'}, hl('Remove',
            'Forget this tablet. If its app connects again it waits for adoption.'))),
          btn('Remove', () => this.remove(t), {look: 'danger', disabled: this.busy}))));
    return el('div', {class: 'cols'}, el('div', {}, left), el('div', {}, right));
  }

  // HA's own history-graph card: the same timeline as HA's history, with the start, end,
  // state and duration of each segment on hover. Kept across renders and fed hass.
  historyCard(t) {
    const ids = [t.entities?.online, t.settings.motion.enabled ? t.entities?.motion : null].filter(Boolean);
    const key = `${t.installation_id}|${ids.join(',')}`;
    if (this._histCard?.key === key) return this._histCard.failed ? undefined : this._histCard.el;
    this._histCard = {key, el: null};
    cardHelpers().then(helpers => {
      if (this._histCard?.key !== key) return;
      const card = helpers.createCardElement({type: 'history-graph', title: 'Last 24 hours', hours_to_show: 24,
        entities: ids.map(entity => ({entity, name: entity === t.entities.online ? 'Online' : 'Motion'}))});
      card.hass = this._hass;
      this._histCard.el = card;
      this.renderSoon();
    }).catch(() => {
      if (this._histCard?.key === key) this._histCard.failed = true;
      this.renderSoon();
    });
    return null;
  }

  renderHistory(t) {
    if (nativeHistory()) {
      const card = this.historyCard(t);
      if (card !== undefined) {
        return el('div', {class: 'hcard'}, card || el('section', {class: 'card'}, el('p', {class: 'empty'}, 'Loading history…')));
      }
    }
    const h = this.history[t.installation_id];
    const bar = (states, onState, cls) => el('div', {class: 'hbar', role: 'img'},
      segments(states).map(([a, b, st]) => {
        const known = st === 'on' || st === 'off';
        return el('span', {class: known ? (st === onState ? cls : (cls === 'on' ? 'off' : 'quiet')) : '',
          style: `left:${(a * 100).toFixed(3)}%;width:${Math.max(0.2, (b - a) * 100).toFixed(3)}%`,
          title: `${st} · ${new Date(Date.now() - (1 - a) * 24 * 3600e3).toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'})}`});
      }));
    return el('section', {class: 'card'},
      el('div', {class: 'head'}, el('div', {class: 'grow'}, el('h2', {}, hl('Last 24 hours',
        'From Home Assistant history. Gray is unknown or not recorded.'))),
      btn('Refresh', () => this.loadHistory(t), {look: 'text'})),
      !h ? el('p', {class: 'empty'}, 'Loading history…')
        : h.error ? el('p', {class: 'empty'}, h.error)
          : el('div', {class: 'hist'},
            el('div', {class: 'hrow'}, el('span', {class: 'lbl'}, 'Online'), bar(h.online, 'on', 'on')),
            t.settings.motion.enabled || (h.motion || []).length > 1
              ? el('div', {class: 'hrow'}, el('span', {class: 'lbl'}, 'Motion'), bar(h.motion, 'on', 'mot')) : null,
            el('div', {class: 'hscale'}, el('span', {}), el('div', {}, el('span', {}, '24 h ago'), el('span', {}, '12 h'), el('span', {}, 'now')))));
  }

  tabDashboard(t) {
    const d = this.draft;
    const dash = d.settings.dashboard;
    const known = [{path: '/', title: 'Default (Overview)'}, ...this.dashboards];
    const isCustom = !known.some(k => k.path === dash.path);
    const set = (patch) => { Object.assign(dash, patch); this.render(); };
    return el('div', {class: 'single'},
      el('section', {class: 'card'},
        el('div', {class: 'head'}, el('div', {}, el('h2', {}, hl('Tablet', 'Name and area of its Home Assistant device.')))),
        el('div', {class: 'fields'},
          el('div', {}, el('label', {class: 'field', for: 'name'}, 'Name'),
            haField(this._hass, {text: {}}, d.name, value => { d.name = value; this.renderSaveState(); }, 'Name', {required: true})),
          el('div', {}, el('label', {class: 'field', for: 'area'}, 'Area'),
            this.areaSelect(d.area_id, value => { d.area_id = value; this.render(); }, 'area')))),
      el('section', {class: 'card'},
        el('div', {class: 'head'}, el('div', {}, el('h2', {}, hl('Dashboard',
          'The page this tablet shows. Offline tablets switch when they reconnect.')))),
        el('div', {class: 'fields'},
          el('div', {}, el('label', {class: 'field', for: 'dash'}, 'Show'),
            haSelect(this._hass, [...known.map(k => [k.path, `${k.title} (${k.path})`]), ['__custom', 'Another path…']],
              isCustom ? '__custom' : dash.path, v => set({path: v === '__custom' ? (isCustom ? dash.path : '/') : v}), 'Show')),
          isCustom || d.customPath ? el('div', {}, el('label', {class: 'field', for: 'path'}, 'Path'),
            haField(this._hass, {text: {}}, dash.path, value => { dash.path = value; d.customPath = true; this.renderSaveState(); }, 'Path', {required: true})) : null),
        el('div', {class: 'fields'},
          el('div', {}, el('label', {class: 'field', for: 'ret'}, 'After someone taps away, go back'),
            haSelect(this._hass, [...RETURN_CHOICES, ...(RETURN_CHOICES.some(([v]) => v === dash.return_after) ? []
              : [[dash.return_after, `After ${duration(dash.return_after)}`]])],
              dash.return_after, v => set({return_after: Number(v)}), 'After someone taps away, go back')))),
    );
  }

  tabScreen(t) {
    const sc = this.draft.settings.screen;
    const rerender = () => this.render();
    const toggle = (label, sub, value, onChange) => switchRow(this._hass, label, sub ? hl(label, sub) : label, value, v => { onChange(v); rerender(); });
    const unitOf = s => s % 3600 === 0 ? 3600 : s % 60 === 0 ? 60 : 1;
    return el('div', {class: 'cols'}, el('div', {},
      el('section', {class: 'card'},
        el('div', {class: 'head'}, el('div', {}, el('h2', {}, hl('Brightness schedule',
          'Each step holds a brightness for a while, then the next step starts. A touch or motion starts again from step 1. A step can show the screensaver: Home Assistant’s clock and weather cards over the dashboard, in its theme. The touch that ends it doesn’t press anything.')))),
        el('div', {class: 'steplist'},
          el('div', {class: 'stephead', 'aria-hidden': 'true'}, el('span', {}, 'Brightness'), el('span', {}, 'Hold for')),
          sc.schedule.map((st, i) => this.stepRow(sc, st, i, rerender))),
        el('div', {class: 'addrow'},
          haButton('Add step', ICONS.plus, () => { sc.schedule.push({level: 10, seconds: 300}); rerender(); }, {disabled: sc.schedule.length >= 6}),
          sc.schedule.length >= 6 ? el('span', {class: 'note'}, 'Up to 6 steps') : null),
        sc.schedule.some(st => st.screensaver) ? this.saverWeather(sc) : null,
        toggle('Screen off after the last step', 'Otherwise it stays at the last step’s brightness.', sc.off_after, v => { sc.off_after = v; }),
        toggle('Wake on touch', 'A touch restarts the schedule. When the screen is off, the touch only wakes it.', sc.wake_on_touch, v => { sc.wake_on_touch = v; })),
      ), el('div', {},
      this.motionCard(t, toggle),
      el('section', {class: 'card'},
        el('div', {class: 'head'}, el('div', {}, el('h2', {}, hl('Night',
          'During these hours no step is brighter than the night maximum.')))),
        toggle('Night limit', null, sc.night.enabled, v => { sc.night.enabled = v; }),
        sc.night.enabled ? el('div', {class: 'fields'},
          el('div', {class: 'narrow'}, el('label', {class: 'field', for: 'nstart'}, 'From'),
            haField(this._hass, {time: {}}, `${sc.night.start}:00`, v => { sc.night.start = v.slice(0, 5); rerender(); }, 'From')),
          el('div', {class: 'narrow'}, el('label', {class: 'field', for: 'nend'}, 'Until'),
            haField(this._hass, {time: {}}, `${sc.night.end}:00`, v => { sc.night.end = v.slice(0, 5); rerender(); }, 'Until')),
          el('div', {class: 'narrow'}, el('label', {class: 'field', for: 'nmax'}, 'Maximum %'),
            haField(this._hass, {number: {min: 0, max: 100, step: 1, mode: 'box', unit_of_measurement: '%'}}, sc.night.max_level,
              v => { sc.night.max_level = Number(v); this.renderSaveState(); }, 'Maximum %'))) : null),
    ));
  }

  // The screensaver (a schedule step) is drawn on the tablet with Home Assistant's own clock
  // and weather cards, so the dashboard's theme applies to it. Only its weather is chosen here.
  saverWeather(sc) {
    const saver = sc.screensaver;
    const weather = Object.keys(this._hass?.states || {}).filter(id => id.startsWith('weather.')).sort();
    return el('div', {class: 'fields'},
      el('div', {}, el('label', {class: 'field', for: 'sweather'}, hl('Screensaver weather',
        'Leave empty to use the first weather entity. Without one, only the clock shows.')),
        weather.length
          ? sel(this._hass, {entity: {domain: 'weather'}}, saver.weather_entity || '',
            v => { saver.weather_entity = v || null; this.renderSaveState(); }, {ariaLabel: 'Screensaver weather'})
          : el('p', {class: 'note'}, 'Home Assistant has no weather entity, so the screensaver shows only the clock.')));
  }

  // One brightness step: HA's number field (%) and duration field when available,
  // otherwise number boxes with a seconds / minutes / hours switch (no browser pickers).
  stepRow(sc, st, i, rerender) {
    const changed = () => this.renderSaveState();
    const n = i + 1;
    const level = haField(this._hass, {number: {min: 0, max: 100, step: 1, mode: 'box', unit_of_measurement: '%'}}, st.level,
      v => { st.level = Number(v); changed(); }, `Step ${n} brightness (%)`);
    const asDuration = sec => ({hours: Math.floor(sec / 3600), minutes: Math.floor(sec % 3600 / 60), seconds: sec % 60});
    let duration;
    if (this._hass && customElements.get?.('ha-selector')) {
      duration = haField(this._hass, {duration: {}}, asDuration(st.seconds), v => {  // A cleared value is ignored.
        st.seconds = Math.max(1, (Number(v?.days) || 0) * 86400 + (Number(v?.hours) || 0) * 3600 + (Number(v?.minutes) || 0) * 60 + (Number(v?.seconds) || 0));
        changed();
      });
    } else {
      const unit = st.seconds % 3600 === 0 ? 3600 : st.seconds % 60 === 0 ? 60 : 1;
      duration = [
        numberField({value: st.seconds / unit, min: 1, label: `Step ${n} duration`,
          onChange: v => { st.seconds = Math.max(1, Math.round(v * unit)); changed(); }}),
        toggleGroup({label: `Step ${n} unit`, value: unit, onChange: u => { st.seconds = Math.max(1, Math.round(st.seconds / unit) * u); rerender(); },
          options: [{value: 1, label: 's'}, {value: 60, label: 'min'}, {value: 3600, label: 'h'}]}),
      ];
    }
    return el('div', {class: 'stepline'},
      el('span', {class: 'num'}, `Step ${n}`),
      el('div', {class: 'lvl'}, el('div', {class: 'mlabel'}, 'Brightness'), level),
      el('div', {class: 'dur'}, el('div', {class: 'mlabel'}, 'Hold for'), el('div', {class: 'durbox'}, duration)),
      sc.schedule.length > 1
        ? ibtn(ICONS.remove, `Remove step ${n}`, () => { sc.schedule.splice(i, 1); rerender(); }, {cls: 'del'})
        : el('span', {class: 'del'}),
      el('div', {class: 'saver'}, switchRow(this._hass, `Step ${n} shows the screensaver`, 'Show the screensaver', !!st.screensaver,
        v => { st.screensaver = v; rerender(); })));
  }

  tabKiosk(t) {
    const d = this.draft;
    const k = d.settings.kiosk;
    const state = t.state?.kiosk || {};
    const rerender = () => this.render();
    const modes = [
      ['off', 'Off', 'A normal app. Home and Recents work as usual.'],
      ['launcher', 'Home app', 'Kaptain becomes the Home screen, so Home always comes back here. The person at the tablet confirms the choice once.'],
      ['locked', 'Locked', state.device_owner
        ? 'Full lock: Home, Recents and notifications are blocked. Allowed apps can still appear.'
        : 'Screen pinning: the person at the tablet confirms it once, and can undo it with a key combination. For a full lock, provision Kaptain as Device Owner.'],
    ];
    return el('div', {class: 'single'},
      el('section', {class: 'card'},
        el('div', {class: 'head'}, el('div', {}, el('h2', {}, 'Kiosk mode'),
          el('p', {}, `Now: ${KIOSK_STATES[state.state] || state.state || 'not reported'}${state.device_owner ? ' · Device Owner' : ''}`))),
        el('div', {class: 'radios'}, radioGroup({label: 'Kiosk mode', value: k.mode, onChange: v => { k.mode = v; rerender(); },
          options: modes.map(([value, label, sub]) => ({value, name: label, label: el('span', {class: 'title'}, hl(label, sub))}))}))),
      el('section', {class: 'card'},
        switchRow(this._hass, 'Hide the sidebar', hl('Hide the sidebar',
          'Home Assistant’s sidebar and its menu button, so nobody at the tablet can open other pages. Only inside the Kaptain app on this tablet.'),
          k.hide_sidebar, v => { k.hide_sidebar = v; rerender(); }),
        switchRow(this._hass, 'Hide the toolbar', hl('Hide the toolbar',
          'The dashboard’s top bar with its title, view tabs, search and edit buttons. If a Home Assistant update changes its layout, these simply stay visible.'),
          k.hide_toolbar, v => { k.hide_toolbar = v; rerender(); }),
        el('div', {class: 'fields'},
          el('div', {}, el('label', {class: 'field', for: 'apps'}, hl('Apps allowed over the lock', 'Android package names, one per line, for example an assistant app. They can appear over a full lock.')),
            textField({multiline: true, rows: 2, ariaLabel: 'Apps allowed over the lock', value: k.allow_packages.join('\n'),
              onInput: value => { k.allow_packages = value.split(/[\s,]+/).filter(Boolean); this.renderSaveState(); },
              onChange: () => this.flush()})))),
      this.adbCard(k, t.state?.adb, state.device_owner),
      el('section', {class: 'card'},
        el('div', {class: 'head'}, el('div', {}, el('h2', {}, hl('Local settings PIN',
          'Tapping the top-left corner of the tablet five times opens its local settings. With a PIN, the PIN is asked first.')))),
        el('div', {class: 'fields'},
          el('div', {}, textField({type: 'password', inputmode: 'numeric', autocomplete: 'new-password', maxlength: 8, value: d.pin,
            label: k.has_pin ? 'New PIN (leave empty to keep the current one)' : 'PIN (4 to 8 digits)',
            onInput: value => { d.pin = value; this.renderSaveState(); }, onChange: () => this.flush()}))),
        k.has_pin ? el('div', {class: 'zone'},
          el('div', {class: 'grow'}, el('div', {class: 'title'}, 'A PIN is set')),
          btn('Remove PIN', () => this.act({type: 'kaptain/tablet/configure',
            installation_ids: [t.installation_id], patch: {kiosk: {pin: null}}}, 'PIN removed.'), {look: 'danger', disabled: this.busy})) : null),
    );
  }

  // Android debugging (ADB), for installing apps: kept on or off by the app as Device Owner.
  adbCard(k, adb, deviceOwner) {
    const rerender = () => this.render();
    const value = k.adb === true ? 'on' : k.adb === false ? 'off' : 'leave';
    const options = [
      ['leave', 'Leave as it is', 'Kaptain does not change Android’s debugging setting.'],
      ['on', 'Always on', 'USB debugging stays on, even if someone turns it off on the tablet, and Wi-Fi stays connected while the screen is off, so apps can be installed with adb.'],
      ['off', 'Always off', 'Debugging stays off, so nobody can connect a computer to the tablet.'],
    ];
    let now;
    if (!adb) now = 'Not reported (needs app 0.22.0 or later).';
    else if (!adb.enabled) now = 'Debugging is off.';
    else if (adb.wifi_listening) now = `Debugging is on, and ADB answers over Wi-Fi on port ${adb.wifi_port}.`;
    else now = 'Debugging is on over USB only. Android forgets ADB over Wi-Fi on every restart: connect a USB cable and run “adb tcpip 5555” once to turn it back on.';
    const owner = deviceOwner === false && k.adb !== null
      ? el('p', {class: 'note'}, 'Kaptain is not Device Owner on this tablet, so it cannot change this setting.') : null;
    return el('section', {class: 'card'},
      el('div', {class: 'head'}, el('div', {}, el('h2', {}, hl('ADB debugging',
        'Android’s debugging connection, used to install and update apps from a computer. Changing it needs Kaptain as Device Owner.')),
        el('p', {}, `Now: ${now}`))),
      owner,
      el('div', {class: 'radios'}, radioGroup({label: 'ADB debugging', value,
        onChange: v => { k.adb = v === 'on' ? true : v === 'off' ? false : null; rerender(); },
        options: options.map(([v, label, sub]) => ({value: v, name: label, label: el('span', {class: 'title'}, hl(label, sub))}))})));
  }

  // Motion lives with the screen (its main use is waking it), though it uses the camera.
  motionCard(t, toggle) {
    const m = this.draft.settings.motion;
    const sc = this.draft.settings.screen;
    const live = t.state?.motion;
    if (!this.draft.settings.camera.enabled) {
      return el('section', {class: 'card disabled'},
        el('div', {class: 'head'}, el('div', {class: 'grow'}, el('h2', {}, hl('Motion',
          'Motion detection uses the camera. Choose Motion only or Security on the Camera tab to use it.')),
          el('p', {}, 'Off: the camera is Off.')),
          btn('Camera tab', () => { this.tab = 'camera'; this.render(); this.toTop(); })),
        switchRow(null, 'Detect motion', 'Detect motion', false, null, {disabled: true}));
    }
    const reading = live && t.settings.motion.enabled
      // Motion state from the live start/stop events; the score comes with periodic reports.
      ? `Now: ${t.motion ? 'motion' : 'quiet'}${live.score != null && live.threshold != null ? ` · score ${live.score} of ${live.threshold}` : ''}`
      : '';
    return el('section', {class: 'card'},
      el('div', {class: 'head'}, el('div', {}, el('h2', {}, hl('Motion',
        'Detected on the tablet with its front camera; only motion start and stop leave the tablet. The score is the latest reading and the movement needed to count as motion.')),
        reading ? el('p', {}, reading) : null)),
      toggle('Detect motion', 'Adds a Motion sensor to this tablet.', m.enabled, v => { m.enabled = v; }),
      m.enabled ? toggle('Wake on motion', 'Motion restarts the brightness schedule, like a touch.', sc.wake_on_motion, v => { sc.wake_on_motion = v; }) : null,
      m.enabled ? el('div', {class: 'fields'},
        el('div', {}, el('label', {class: 'field', for: 'sens'}, 'Sensitivity'),
          haField(this._hass, {number: {min: 1, max: 100, step: 1, mode: 'slider'}}, m.sensitivity,
            v => { m.sensitivity = Number(v); this.renderSaveState(); }, 'Sensitivity')),
        el('div', {class: 'narrow'}, el('label', {class: 'field', for: 'cool'}, 'Clear after (s)'),
          haField(this._hass, {number: {min: 2, max: 600, step: 1, mode: 'box', unit_of_measurement: 's'}}, m.cooldown,
            v => { m.cooldown = Number(v); this.renderSaveState(); }, 'Clear after (s)'))) : null);
  }

  tabCamera(t) {
    const c = this.draft.settings.camera;
    const rerender = () => this.render();
    const camState = t.state?.camera || {};
    const saved = t.settings.camera.enabled;
    const camEntity = t.entities?.camera;
    const m = this.draft.settings.motion;
    const access = !c.enabled ? 'off' : c.security ? 'security' : 'motion';
    const modes = [
      ['off', 'Off', 'The camera is not used at all: no motion detection, pictures or video.'],
      ['motion', 'Motion only', 'Used on the tablet for motion detection (settings on the Screen tab). No pictures leave the tablet, except the preview and snapshot below when you check the camera. No camera appears in Home Assistant.'],
      ['security', 'Security', 'Also streams all the time into a camera entity in Home Assistant, for recording, dashboards and other camera uses. About 200 KB/s. Motion detection keeps working.'],
    ];
    const setAccess = value => {
      c.enabled = value !== 'off';
      c.security = value === 'security';
      if (value === 'off') m.enabled = false;
      if (value === 'motion') m.enabled = true;
      rerender();
    };
    return el('div', {class: 'cols'}, el('div', {},
      el('section', {class: 'card'},
        el('div', {class: 'head'}, el('div', {}, el('h2', {}, 'Camera'),
          el('p', {}, `Now: ${CAMERA_STATES[camState.state] || camState.state || 'Off'}${camState.streaming ? ` · streaming ${camState.fps || 0} fps` : ''}${camState.streaming && camState.stream_size ? ` · ${camState.stream_size.replace('x', ' × ')}` : ''}`))),
        el('div', {class: 'radios'}, radioGroup({label: 'Camera use', value: access, onChange: setAccess,
          options: modes.map(([value, label, sub]) => ({value, name: label, label: el('span', {class: 'title'}, hl(label, sub))}))})),
        c.enabled ? el('div', {class: 'fields'},
          el('div', {class: 'narrow'}, el('label', {class: 'field', for: 'rot'}, 'Rotate'),
            haSelect(this._hass, [0, 90, 180, 270].map(v => [v, `${v}°`]), c.rotation, v => { c.rotation = Number(v); rerender(); }, 'Rotate')),
          el('div', {}, el('label', {class: 'field'}, hl('Orientation', 'Follow screen: the picture turns with the tablet’s screen, so its shape changes when the screen does. Landscape or Portrait keep one shape whatever the screen does, for recorders that need a fixed size. Rotate corrects a camera mounted the wrong way round, on top of this.')),
            haSelect(this._hass, [['screen', 'Follow screen'], ['landscape', 'Landscape'], ['portrait', 'Portrait']], c.orientation || 'screen',
              v => { c.orientation = v; rerender(); }, 'Orientation'))) : null,
        c.enabled ? this.streamFields(c, camState, t.settings.camera.resolution, rerender) : null)),
      el('div', {},
      el('section', {class: 'card'},
        el('div', {class: 'head'}, el('div', {class: 'grow'}, el('h2', {}, hl('Check the camera',
          'Live preview and snapshot, only for administrators here. In Motion only, the tablet streams only while the preview is open.')),
          saved ? null : el('p', {}, 'Choose Motion only or Security and save first.'))),
        el('div', {class: 'toolbar'},
          btn(this.preview ? 'Stop preview' : 'Start preview', () => this.preview ? (this.stopPreview(), rerender()) : this.startPreview(t),
            {disabled: !saved || !t.online}),
          btn('Snapshot', () => this.snapshot(t), {disabled: this.busy || !saved || !t.online}),
          camEntity ? btn('Open camera entity', () => this.moreInfo(camEntity)) : null),
        this.preview ? el('img', {class: 'preview', alt: `Camera of ${t.display_name}`, src: this.preview}) : null,
        !this.preview && this.snapshotUrl ? el('img', {class: 'preview', alt: `Snapshot from ${t.display_name}`, src: this.snapshotUrl}) : null),
    ));
  }

  // Voice: the tablet as a Home Assistant voice satellite (Assist satellite entity). The
  // microphone is used only while a conversation runs. The assistant pipeline and
  // finished-speaking detection are entities on the tablet's device page, not set here.
  tabVoice(t) {
    if (!this.draft.settings.voice) {  // Settings saved before voice existed: start from its defaults.
      this.draft.settings.voice = {enabled: false, wake_word: null, button: true, volume: null, sounds: true, stop_word: false, follow_up: false,
        wake_sensitivity: 'normal', noise_reduction: 0};
      this.draft.base.settings.voice ||= clone(this.draft.settings.voice);
    }
    const v = this.draft.settings.voice;
    const rerender = () => this.render();
    const live = t.state?.voice || {};
    const words = live.wake_words || [];
    const toggle = (label, sub, value, onChange) => switchRow(this._hass, label, hl(label, sub), value, val => { onChange(val); rerender(); });
    const options = [['', 'None (button and Home Assistant only)'], ...words.map(w => [w.id, w.wake_word])];
    if (v.wake_word && !words.some(w => w.id === v.wake_word)) options.push([v.wake_word, `${v.wake_word} (not reported by the tablet)`]);
    return el('div', {class: 'single'},
      el('section', {class: 'card'},
        el('div', {class: 'head'}, el('div', {}, el('h2', {}, 'Voice'),
          el('p', {}, `Now: ${t.settings.voice?.enabled ? VOICE_STATES[live.state] || live.state || 'not reported' : 'Off'}${live.microphone === 'busy' ? ' · another app is using the microphone' : ''}`))),
        toggle('Use voice', 'The tablet becomes a Home Assistant voice device (an Assist satellite). The microphone is used only while a conversation runs. Off: the microphone is never used.',
          v.enabled, val => { v.enabled = val; }),
        v.enabled ? toggle('Microphone button on the screen', 'A button in the bottom-right corner of the tablet’s screen that starts a conversation. With a wake word chosen you can turn it off.',
          v.button, val => { v.button = val; }) : null,
        v.enabled ? toggle('Sounds', 'A short tone when the tablet starts listening, and a softer one when it has heard you and is working on the answer. Needs app 0.10.0 or later.',
          v.sounds !== false, val => { v.sounds = val; }) : null,
        v.enabled ? toggle('Say “stop” to interrupt', 'While an answer or announcement plays, the tablet listens on the device for “stop” and stops talking. Nothing is sent to Home Assistant for it. Tapping the conversation card on the screen also stops it. Needs app 0.13.0 or later.',
          !!v.stop_word, val => { v.stop_word = val; }) : null,
        v.enabled ? toggle('Keep listening after an answer', 'After an answer the tablet listens for a few more seconds, so you can ask a follow-up (“and in the bedroom?”) without the wake word. The assistant remembers what you just said. The assistant decides: after its agent’s answers it listens only when the agent expects a reply (its answer ends with a question), so after “thank you” it doesn’t; after a command Home Assistant carried out by itself it always listens briefly. If nobody speaks it stops quietly, and nothing is sent for speech to text. To interrupt an answer with a new question, say the wake word while the tablet talks (app 0.16.0 or later). Saying “stop” or tapping the card ends it. Off: it listens again only when the assistant asks you something. Needs app 0.15.0 or later.',
          !!v.follow_up, val => { v.follow_up = val; }) : null,
        v.enabled ? this.voiceVolume(t, v, live) : null,
        v.enabled ? (words.length
          ? el('div', {class: 'fields'},
            el('div', {}, el('label', {class: 'field'}, hl('Wake word', 'The tablet listens for this word on the device and starts a conversation when it hears it.')),
              haSelect(this._hass, options, v.wake_word || '', val => { v.wake_word = val || null; rerender(); }, 'Wake word')),
            v.wake_word ? el('div', {}, el('label', {class: 'field'}, hl('Wake word sensitivity',
              'How readily the wake word wakes the tablet. Lower it if the tablet wakes when nobody said the word (TV, music, conversation): it then needs to be surer, for a little longer, before it wakes, so now and then you may need to say the word again. While an answer plays the tablet is always one step less sensitive, because it hears its own voice. Needs app 0.20.0 or later.')),
              haSelect(this._hass, WAKE_SENSITIVITIES, v.wake_sensitivity || 'normal', val => { v.wake_sensitivity = val; rerender(); }, 'Wake word sensitivity')) : null)
          : el('p', {class: 'hint'}, 'Wake word: the tablet’s app can’t listen for a wake word yet, so conversations start from the microphone button, the Talk button or Home Assistant.')) : null,
        v.enabled ? el('div', {class: 'fields'},
          el('div', {}, el('label', {class: 'field'}, hl('Reduce background noise',
            'Lowers steady background noise (a fan, an air conditioner, traffic hum) in what speech to text hears, so you are understood better. It does not remove voices, so a TV talking is still heard. Done in Home Assistant, with the same noise reduction it uses for other voice devices; higher levels can make quiet speech harder to understand. Works with any app version.')),
            haSelect(this._hass, NOISE_LEVELS, String(v.noise_reduction || 0), val => { v.noise_reduction = Number(val); rerender(); }, 'Reduce background noise'))) : null,
        v.enabled ? el('p', {class: 'hint'}, 'The assistant and finished-speaking detection are set on the tablet’s device page in Home Assistant (its Assistant and Finished speaking detection entities). Its Talk button starts a conversation.') : null,
        v.enabled && t.device_id ? el('div', {class: 'zone'},
          btn('Device page', () => this.navigate(`/config/devices/device/${t.device_id}`), {icon: ICONS.open})) : null),
      t.settings.voice?.enabled ? this.assistantCard(t) : null,
      this.wakeWordsCard(t),
      this.voiceLogCard(t),
      this.voiceNamesCard(t),
    );
  }

  // The assistant the tablet uses. A command Home Assistant understands takes it a few
  // hundredths of a second; the same command through an agent (an AI) takes seconds. With
  // "prefer handling commands locally" Home Assistant tries first and asks the agent only
  // for the rest.
  async loadAssistant(t) {
    const id = t.installation_id;
    this.assistant = {id};
    try {
      const info = await this._hass.callWS({type: 'kaptain/voice/assistant', installation_id: id});
      if (this.assistant?.id === id) this.assistant = {id, info};
    } catch (err) {
      if (this.assistant?.id === id) this.assistant = {id, error: err.message || 'Could not read the assistant.'};
    }
    this.render();
  }

  assistantCard(t) {
    if (this.assistant?.id !== t.installation_id) this.loadAssistant(t);
    const {info, error} = this.assistant?.id === t.installation_id ? this.assistant : {};
    const slow = info && !info.agent_is_local && !info.prefer_local;
    return el('section', {class: 'card'},
      el('div', {class: 'head'},
        el('div', {class: `icon${slow ? ' warn' : ''}`}, svg(ICONS.wake)),
        el('div', {class: 'grow'},
          el('h2', {}, hl('Assistant', 'The Home Assistant assistant this tablet uses, chosen with its Assistant entity. Home Assistant answers a command it understands in a few hundredths of a second; an agent such as an AI takes seconds.')),
          el('p', {}, error || (!info ? 'Loading…'
            : info.agent_is_local ? `${info.name}: Home Assistant answers every command by itself.`
            : info.prefer_local ? `${info.name}: Home Assistant answers the commands it understands by itself and asks ${info.agent_name} for the rest.`
            : `${info.name}: every command goes to ${info.agent_name}, even ones Home Assistant could answer by itself much faster.`)))),
      slow ? el('div', {class: 'zone'},
        btn('Answer simple commands locally', async () => {
          const result = await this.act({type: 'kaptain/voice/assistant/prefer_local', installation_id: t.installation_id},
            'Home Assistant now answers the commands it understands by itself first.');
          if (result) this.assistant = {id: t.installation_id, info: result};
          this.render();
        }, {look: 'primary', disabled: this.busy}),
        el('p', {class: 'hint'}, `Turns on “Prefer handling commands locally” for ${info.name}, so it applies to every device that uses it.`)) : null,
      info && info.prompt != null ? this.promptEditor(t, info) : null);
  }

  // The agent's instructions, edited here beside the conversations they shape. Saved to
  // the agent itself, so every device that uses it gets them.
  promptEditor(t, info) {
    const draft = this.promptDraft?.id === t.installation_id ? this.promptDraft : (this.promptDraft = {id: t.installation_id, text: info.prompt});
    return el('div', {class: 'fields'},
      el('div', {}, el('label', {class: 'field'}, hl(`Instructions for ${info.agent_name}`,
        'What the assistant’s agent is told before every conversation: how to answer, what to do when it didn’t understand, when to stay quiet. Answering only “(silêncio)” (or “silence”) makes the tablet say nothing. Saved to the agent, so they apply to every device that uses it.')),
        haField(this._hass, {text: {multiline: true}}, draft.text, v => { draft.text = v; }, `Instructions for ${info.agent_name}`),
        el('div', {class: 'toolbar'},
          btn('Save instructions', async () => {
            const result = await this.act({type: 'kaptain/voice/assistant/prompt', installation_id: t.installation_id, prompt: draft.text},
              'Instructions saved.');
            if (result) { this.assistant = {id: t.installation_id, info: result}; this.promptDraft = {id: t.installation_id, text: result.prompt}; }
            this.render();
          }, {look: 'primary', disabled: this.busy}),
          btn('Undo changes', () => { this.promptDraft = {id: t.installation_id, text: info.prompt}; this.render(); },
            {look: 'text'}))));
  }

  // Custom wake words: microWakeWord models (a .tflite and its .json description) added
  // here for every tablet. Each tablet downloads them and then offers them as wake words.
  async loadWakeWords() {
    this.wakeWords = {...(this.wakeWords || {}), loading: true};
    try {
      const result = await this._hass.callWS({type: 'kaptain/wake_words'});
      this.wakeWords = {items: result?.wake_words || [], loaded: true};
    } catch (err) {
      this.wakeWords = {items: [], error: err.message || 'Could not load the custom wake words.', loaded: true};
    }
    this.render();
  }

  // Asks for the model files: the .tflite and its .json, chosen together.
  pickWakeWordFiles() {
    const input = document.createElement('input');
    input.type = 'file';
    input.multiple = true;
    input.accept = '.tflite,.json';
    input.addEventListener('change', () => this.addWakeWord([...(input.files || [])]));
    input.click();
  }

  async addWakeWord(files) {
    const json = files.find(f => f.name.toLowerCase().endsWith('.json'));
    const model = files.find(f => f.name.toLowerCase().endsWith('.tflite'));
    if (!json || !model) {
      this.say('Choose both files of the wake word: the model (.tflite) and its description (.json).', true);
      this.render();
      return;
    }
    let manifest;
    try {
      manifest = JSON.parse(await json.text());
    } catch (err) {
      this.say(`${json.name} is not valid JSON.`, true);
      this.render();
      return;
    }
    const bytes = new Uint8Array(await model.arrayBuffer());
    let binary = '';
    for (let i = 0; i < bytes.length; i += 0x8000) binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
    // The model's own file name names it, whatever the description says.
    manifest = {...manifest, model: model.name};
    const result = await this.act({type: 'kaptain/wake_words/add', manifest, model: btoa(binary)},
      r => `Added “${r.wake_word.wake_word}”. Tablets download it and then offer it as a wake word.`);
    if (result) this.wakeWords = {items: result.wake_words, loaded: true};
    this.render();
  }

  async removeWakeWord(w) {
    const ok = await this.dialog({
      title: `Remove “${w.wake_word}”?`,
      text: 'Every tablet deletes the model. Tablets that listen for it stop listening for a wake word.',
      confirm: 'Remove', danger: true,
    });
    if (!ok) return;
    const result = await this.act({type: 'kaptain/wake_words/remove', wake_word_id: w.id}, `Removed “${w.wake_word}”.`);
    if (result) this.wakeWords = {items: result.wake_words, loaded: true};
    this.render();
  }

  async setWakeWordCutoff(w, cutoff) {
    const result = await this.act({type: 'kaptain/wake_words/cutoff', wake_word_id: w.id, probability_cutoff: cutoff});
    if (result) this.wakeWords = {items: result.wake_words, loaded: true};
    this.render();
  }

  wakeWordsCard(t) {
    if (!this.wakeWords) this.loadWakeWords();
    const ww = this.wakeWords || {};
    const live = t.state?.voice || {};
    const ready = new Set((live.wake_words || []).map(w => w.id));
    const errors = Object.fromEntries((live.wake_word_errors || []).map(e => [e.id, e.error]));
    const status = w => ready.has(w.id) ? 'Ready on this tablet'
      : errors[w.id] ? `This tablet: ${errors[w.id]}`
      : !t.settings.voice?.enabled ? 'This tablet downloads it once Use voice is on'
      : !t.online ? 'This tablet downloads it when it is back online'
      : 'Downloading to this tablet (needs app 0.14.0 or later)';
    const cutoffs = w => {
      const values = [...new Set([0.5, 0.6, 0.7, 0.8, 0.85, 0.9, 0.93, 0.95, 0.97, 0.99, w.default_cutoff, w.probability_cutoff])]
        .filter(v => v != null).sort((a, b) => a - b);
      return values.map(v => [String(v), `${v.toFixed(2)}${v === w.default_cutoff ? ' (the model’s own)' : ''}`]);
    };
    const row = w => el('div', {class: 'row vrow'},
      el('div', {class: 'grow'},
        el('div', {class: 'title'}, w.wake_word),
        el('div', {class: 'sub'}, [`${Math.round(w.size / 1024)} KB`, (w.trained_languages || []).join(', ') || null, status(w)]
          .filter(Boolean).join(' · '))),
      el('div', {class: 'narrow'}, haSelect(this._hass, cutoffs(w), String(w.probability_cutoff),
        v => { const value = Number(v); if (value !== w.probability_cutoff) this.setWakeWordCutoff(w, value === w.default_cutoff ? null : value); },
        `How sure ${w.wake_word} must be`)),
      ibtn(ICONS.remove, `Remove ${w.wake_word}`, () => this.removeWakeWord(w), {disabled: this.busy}));
    const items = ww.items || [];
    return el('section', {class: 'card'},
      el('div', {class: 'head'}, el('div', {class: 'grow'},
        el('h2', {}, hl('Custom wake words', 'microWakeWord models, as ESPHome uses them: a model (.tflite) and its description (.json). Every tablet downloads them and then offers them under Wake word. The number is how sure the model must be before the tablet wakes: higher means fewer false wakes, lower means it hears you more easily. Each tablet’s Wake word sensitivity (Lower, Lowest) makes it surer still on top of this number.')),
        el('p', {}, ww.error || (!ww.loaded ? 'Loading…' : items.length ? 'For every tablet.' : 'None yet. Add a model and its description to listen for your own word.')))),
      ...items.map(row),
      el('div', {class: 'toolbar'}, btn('Add wake word', () => this.pickWakeWordFiles(), {icon: ICONS.plus, disabled: this.busy})));
  }

  // Names Assist knows rooms and devices by. Speech to text writes what a word sounds
  // like, so a room name that sounds like another word needs that word as another name.
  async loadVoiceNames() {
    this.voiceNames = {...(this.voiceNames || {}), loading: true};
    try {
      const result = await this._hass.callWS({type: 'kaptain/voice/names'});
      this.voiceNames = {...result, loaded: true};
    } catch (err) {
      this.voiceNames = {error: err.message || 'Could not load the names.', loaded: true};
    }
    this.render();
  }

  async setAliases(target, aliases, done) {
    const result = await this.act({type: 'kaptain/voice/names/set', ...target, aliases}, done);
    if (result) this.loadVoiceNames();
  }

  voiceNamesCard(t) {
    if (!this.voiceNames) this.loadVoiceNames();
    const n = this.voiceNames || {};
    const draft = this.nameDraft ||= {};
    const targets = [...(n.areas || []).map(a => [`area:${a.area_id}`, `Room: ${a.name}`]),
      ...(n.entities || []).map(e => [`entity:${e.entity_id}`, `Device: ${e.name}`])];
    const targetOf = key => {
      const [kind, id] = key.split(/:(.*)/s);
      const item = kind === 'area' ? n.areas.find(a => a.area_id === id) : n.entities.find(e => e.entity_id === id);
      return item && {target: kind === 'area' ? {area_id: id} : {entity_id: id}, item};
    };
    const add = (key, word) => {
      const found = key && targetOf(key);
      const name = (word || '').trim();
      if (!found || !name) return;
      draft[`text:${key}`] = '';
      this.setAliases(found.target, [...found.item.aliases, name], `“${name}” is now another name for ${found.item.name}.`);
    };
    const remove = (found, alias) =>
      this.setAliases(found.target, found.item.aliases.filter(a => a !== alias), `Removed “${alias}”.`);
    const itemRow = (key, item, kindLabel) => el('div', {class: 'row vrow'},
      el('div', {class: 'grow'},
        el('div', {class: 'title'}, item.name),
        el('div', {class: 'sub'}, kindLabel),
        el('div', {class: 'chips'}, ...item.aliases.map(alias => el('span', {class: 'chip info'}, alias, ' ',
          el('a', {href: '#', class: 'x', 'aria-label': `Remove ${alias}`, onclick: e => { e.preventDefault(); remove(targetOf(key), alias); }}, '×'))),
        item.aliases.length ? null : el('span', {class: 'chip'}, 'No other names'))),
      el('div', {class: 'narrow'}, haField(this._hass, {text: {}}, draft[`text:${key}`] || '', v => { draft[`text:${key}`] = v; }, `Another name for ${item.name}`)),
      btn('Add', () => add(key, draft[`text:${key}`]), {look: 'text', disabled: this.busy, ariaLabel: `Add a name for ${item.name}`}));
    const withNames = (n.entities || []).filter(e => e.aliases.length);
    return el('section', {class: 'card'},
      el('div', {class: 'head'}, el('div', {class: 'grow'},
        el('h2', {}, hl('Names Assist understands', 'Rooms and the devices exposed to Assist, with their other names (aliases in Home Assistant). Speech to text writes what a word sounds like: a room name that sounds like another word, or is in another language, is often heard as that word. Add the word you see in Recent conversations as another name and Home Assistant understands it, usually by itself and much faster than an agent.')),
        el('p', {}, n.error || (n.loaded ? 'Changes apply to every voice device in Home Assistant, not only this tablet.' : 'Loading…')))),
      (n.suggestions || []).length ? el('div', {},
        el('div', {class: 'group'}, 'Heard but not understood'),
        ...n.suggestions.map(sg => el('div', {class: 'row vrow'},
          el('div', {class: 'grow'},
            el('div', {class: 'title'}, `“${sg.word}”`),
            el('div', {class: 'sub'}, `${plural(sg.count, 'time')} · e.g. “${sg.example}”`)),
          el('div', {}, haSelect(this._hass, [['', 'Another name for…'], ...targets], draft[`sg:${sg.word}`] || '',
            v => { draft[`sg:${sg.word}`] = v; this.render(); }, `Make “${sg.word}” another name for`)),
          btn('Add', () => add(draft[`sg:${sg.word}`], sg.word), {disabled: this.busy || !draft[`sg:${sg.word}`]})))) : null,
      (n.areas || []).length ? el('div', {}, el('div', {class: 'group'}, 'Rooms'),
        ...n.areas.map(a => itemRow(`area:${a.area_id}`, a, 'Room'))) : null,
      withNames.length ? el('div', {}, el('div', {class: 'group'}, 'Devices with other names'),
        ...withNames.map(e => itemRow(`entity:${e.entity_id}`, e, e.entity_id))) : null,
      el('div', {class: 'toolbar'}, btn('Refresh', () => this.loadVoiceNames(), {look: 'text'})));
  }

  // Recent conversations: what was heard, the answer, who answered it and how long the
  // person waited. Loaded when the tab opens; Refresh fetches the latest.
  async loadVoiceLog(t) {
    const id = t.installation_id;
    this.voiceLog = {id, items: this.voiceLog?.id === id ? this.voiceLog.items : null};
    try {
      const result = await this._hass.callWS({type: 'kaptain/voice/log', installation_id: id});
      if (this.voiceLog?.id === id) this.voiceLog.items = result?.conversations || [];
    } catch (err) {
      if (this.voiceLog?.id === id) this.voiceLog.error = err.message || 'Could not load the conversations.';
    }
    this.render();
  }

  voiceLogCard(t) {
    if (this.voiceLog?.id !== t.installation_id) this.loadVoiceLog(t);
    const log = this.voiceLog?.id === t.installation_id ? this.voiceLog : {};
    const items = log.items || [];
    const answered = items.filter(c => !c.error && c.heard);
    // Until the answer was heard (tablets with app 0.19.0+), else until it was sent.
    const waits = answered.map(c => c.timings?.heard ?? c.timings?.wait).filter(w => w != null).sort((a, b) => a - b);
    const median = waits.length ? waits[Math.floor((waits.length - 1) / 2)] : null;
    const decided = answered.filter(c => c.local != null);
    const local = decided.filter(c => c.local).length;
    const summary = items.length
      ? [`${plural(items.length, 'conversation')}`,
        median != null ? `answers start ${seconds(median)} after speaking (median)` : null,
        decided.length ? `${Math.round(local * 100 / decided.length)}% answered by Home Assistant itself` : null].filter(Boolean).join(' · ')
      : null;
    return el('section', {class: 'card'},
      el('div', {class: 'head'}, el('div', {class: 'grow'},
        el('h2', {}, hl('Recent conversations', 'The last 50 conversations on this tablet: what Home Assistant heard, its answer, whether Home Assistant answered by itself or asked the conversation agent, and how long each step took. No audio is kept. Use it to find misheard words (add them as another name for the room or device) and slow steps.')),
        el('p', {}, log.error || (log.items == null ? 'Loading…' : summary || 'No conversations yet.')))),
      items.length ? el('div', {class: 'vlog'}, ...items.map(c => this.voiceLogRow(c))) : null,
      el('div', {class: 'toolbar'},
        btn('Refresh', () => this.loadVoiceLog(t), {look: 'text'}),
        items.length ? btn('Clear', async () => {
          if (await this.act({type: 'kaptain/voice/log/clear', installation_id: t.installation_id}, 'Conversations cleared.')) this.loadVoiceLog(t);
        }, {look: 'text', disabled: this.busy}) : null));
  }

  voiceLogRow(c) {
    const tm = c.timings || {};
    const steps = [['Speech to text', tm.stt], [c.local ? 'Home Assistant' : 'Agent', tm.agent], ['Voice', tm.tts],
      ['Sound starts', tm.playback]]
      .filter(([, ms]) => ms != null).map(([label, ms]) => `${label} ${seconds(ms)}`);
    const chips = [
      c.error ? el('span', {class: 'chip warn'}, c.error) : null,
      c.local === true ? el('span', {class: 'chip on'}, 'Home Assistant') : null,
      c.local === false ? el('span', {class: 'chip info'}, 'Agent') : null,
      (tm.heard ?? tm.wait) != null
        ? el('span', {class: `chip${(tm.heard ?? tm.wait) > 3000 ? ' warn' : ''}`}, `Answer after ${seconds(tm.heard ?? tm.wait)}`) : null,
      c.wake_word ? el('span', {class: 'chip'}, c.wake_word) : null,
      c.source === 'follow_up' ? el('span', {class: 'chip'}, 'Follow-up') : null,
      c.ignored ? el('span', {class: 'chip'}, 'Ignored: not for the assistant') : null,
    ].filter(Boolean);
    return el('div', {class: 'row vrow'},
      el('div', {class: 'grow'},
        el('div', {class: 'title'}, c.heard ? `“${c.heard}”` : c.error ? 'Nothing understood' : '(nothing heard)'),
        (c.spoken || c.answer) ? el('div', {class: 'sub'}, c.spoken || c.answer) : null,
        c.thinking ? el('div', {class: 'sub', title: 'Written before using a tool; not spoken'}, `Thought (not spoken): ${c.thinking}`) : null,
        el('div', {class: 'sub'}, [c.started ? clock(c.started) : null, ...steps].filter(Boolean).join(' · ')),
        chips.length ? el('div', {class: 'chips'}, ...chips) : null));
  }

  // How loud answers and announcements play, with a test that speaks at the chosen volume
  // before it is saved. Until a volume is chosen the slider shows the tablet's own.
  voiceVolume(t, v, live) {
    const shown = v.volume ?? live.volume ?? 50;
    const canTest = t.online && t.settings.voice?.enabled && !this.busy;
    return el('div', {class: 'fields'},
      el('div', {}, el('label', {class: 'field'}, hl('Volume',
        v.volume == null ? 'Answers play at the tablet’s own volume until you choose one here.' : 'How loud answers and announcements play.')),
        haField(this._hass, {number: {min: 0, max: 100, step: 5, mode: 'slider', unit_of_measurement: '%'}}, shown,
          val => { v.volume = Number(val); this.renderSaveState(); }, 'Volume')),
      el('div', {class: 'zone'},
        btn('Test', () => this.act({type: 'kaptain/voice/test', installation_id: t.installation_id, volume: v.volume ?? shown}, 'Test played.'),
          {disabled: !canTest}),
        el('p', {class: 'hint'}, canTest ? 'Test speaks a sentence on the tablet at this volume without saving it.'
          : 'Test works once Voice is on and saved, with the tablet online.')));
  }

  // Stream size, JPEG quality and frame rate, offering only what this tablet's camera
  // reports. Larger, sharper and faster streams cost more Wi-Fi and Home Assistant CPU.
  streamFields(c, camState, savedSize, rerender) {
    const caps = camState.capabilities;
    if (!caps?.sizes?.length) {
      return el('p', {class: 'hint'}, 'Stream size, quality and frame rate can be chosen once the tablet’s app (0.4.0 or later) reports what its camera supports.');
    }
    const sizes = [['', 'Default (640 wide)'], ...caps.sizes.map(v => [v, v.replace('x', ' × ')])];
    if (c.resolution && !caps.sizes.includes(c.resolution)) sizes.push([c.resolution, `${c.resolution.replace('x', ' × ')} (not supported)`]);
    const top = caps.max_fps || 30;
    const rates = [...new Set([1, 2, 5, 10, 15, 20, 25, 30, 60].filter(v => v <= top).concat([top, c.max_fps]))].sort((a, b) => a - b);
    const qualities = [...new Set([40, 50, 60, 65, 70, 75, 80, 85, 90, 95, 100, c.quality])].sort((a, b) => a - b);
    const mark = (v, d) => v === d ? `${v} (default)` : String(v);
    return el('div', {},
      el('p', {class: 'hint'}, hl('Stream', 'For the live preview, the Security camera entity and anything recording it. Larger, sharper and faster streams use more Wi-Fi and Home Assistant CPU. Changing the size or frame rate restarts the camera for a moment.')),
      el('div', {class: 'fields'},
        el('div', {}, el('label', {class: 'field'}, 'Resolution'),
          haSelect(this._hass, sizes, c.resolution || '', v => { c.resolution = v || null; rerender(); }, 'Resolution')),
        el('div', {class: 'narrow'}, el('label', {class: 'field'}, 'JPEG quality'),
          haSelect(this._hass, qualities.map(v => [v, mark(v, 65)]), c.quality, v => { c.quality = Number(v); rerender(); }, 'JPEG quality')),
        el('div', {class: 'narrow'}, el('label', {class: 'field'}, 'Frame rate'),
          haSelect(this._hass, rates.map(v => [v, v === 15 ? `${v} fps (default)` : `${v} fps`]), c.max_fps, v => { c.max_fps = Number(v); rerender(); }, 'Frame rate'))),
      // The camera may not accept every size it lists: say what it really streams.
      savedSize && camState.streaming && camState.stream_size && dims(camState.stream_size) !== dims(savedSize)
        ? el('p', {class: 'hint'}, `The tablet streams ${camState.stream_size.replace('x', ' × ')}: the closest size its camera accepts for ${savedSize.replace('x', ' × ')}.`) : null);
  }

  // Typing in a field must not rebuild the page (it would lose focus): only refresh Save.
  renderSaveState() {
    const save = this.shadowRoot.querySelector?.('#save');
    if (save) save.disabled = this.busy || !this.dirty() || !!this.draftError();
  }

  // HA's select can't hold an empty value, so "No area" is the '__none' choice.
  areaSelect(value, onChange) {
    return haSelect(this._hass, [['__none', 'No area'], ...this.areas.map(a => [a.id, a.name])], value || '__none',
      v => onChange(v === '__none' ? '' : v), 'Area');
  }

  renderOverlay() {
    const o = this.overlay;
    if (!o) return null;
    const f = o.form;
    const v = f?.values;
    const form = f ? el('div', {class: 'fields'},
      f.name ? el('div', {}, el('label', {class: 'field', for: 'dname'}, 'Name'),
        haField(this._hass, {text: {}}, v.name, value => { v.name = value; }, 'Name', {required: true})) : null,
      f.area ? el('div', {}, el('label', {class: 'field', for: 'darea'}, 'Area'),
        this.areaSelect(v.area_id, value => { v.area_id = value; }, 'darea')) : null,
      f.path ? el('div', {}, el('label', {class: 'field', for: 'dpath'}, 'Page'),
        haSelect(this._hass, [{path: '/', title: 'Default (Overview)'}, ...this.dashboards].map(k => [k.path, `${k.title} (${k.path})`]),
          v.path, value => { v.path = value; }, 'Page')) : null,
      f.mode ? el('div', {}, el('label', {class: 'field', for: 'dmode'}, 'Mode'),
        haSelect(this._hass, [['off', 'Off'], ['launcher', 'Home app'], ['locked', 'Locked']], v.mode, value => { v.mode = value; }, 'Mode')) : null,
      f.choice ? radioGroup({label: o.title, value: v.cams, onChange: value => { v.cams = value; },
        options: f.choice.map(([value, label, sub]) => ({value, name: label,
          label: el('div', {}, el('div', {class: 'title'}, label), el('div', {class: 'sub'}, sub))}))}) : null,
      f.apk ? el('div', {}, el('label', {class: 'field', for: 'dapk'}, 'App'),
        haSelect(this._hass, f.apk.map(a => [a.file, `${appLabel(a)} (${a.file})`]), v.apk, value => { v.apk = value; }, 'App')) : null,
      f.url ? el('div', {}, el('label', {class: 'field', for: 'durl'}, 'Home Assistant address the tablet can reach'),
        haField(this._hass, {text: {type: 'url'}}, v.url, value => { v.url = value; }, 'Home Assistant address', {required: true})) : null,
      f.wifi ? el('div', {}, el('label', {class: 'field', for: 'dssid'}, 'Wi-Fi network (optional)'),
        haField(this._hass, {text: {}}, v.ssid, value => { v.ssid = value; }, 'Wi-Fi network')) : null,
      f.wifi ? el('div', {}, el('label', {class: 'field', for: 'dpass'}, 'Wi-Fi password'),
        haField(this._hass, {text: {type: 'password'}}, v.password, value => { v.password = value; }, 'Wi-Fi password')) : null,
      f.wifi ? el('div', {}, el('label', {class: 'field', for: 'dsec'}, 'Wi-Fi security'),
        haSelect(this._hass, [['WPA', 'WPA / WPA2'], ['WEP', 'WEP'], ['NONE', 'None (open)']], v.security, value => { v.security = value; }, 'Wi-Fi security')) : null,
      f.source ? el('div', {}, el('label', {class: 'field', for: 'dsrc'}, 'Copy from'),
        haSelect(this._hass, f.source.map(t => [t.installation_id, t.display_name]), v.source, value => { v.source = value; }, 'Copy from')) : null) : null;
    return [el('div', {class: 'scrim', onclick: () => this.dismiss(false)}),
      el('div', {class: 'dialog', role: 'alertdialog', 'aria-modal': 'true', 'aria-label': o.title},
        el('h2', {}, o.title),
        o.targets?.length ? el('div', {class: 'targets'}, el('strong', {}, `${plural(o.targets.length, 'tablet')}: `), o.targets.join(', ')) : null,
        o.body || null, o.text ? el('p', {}, o.text) : null, form,
        el('div', {class: 'actions'},
          o.cancel === false ? null : btn('Cancel', () => this.dismiss(false), {look: 'text'}),
          btn(o.confirm, () => this.dismiss(true), {look: o.danger ? 'dangerFill' : 'primary', cls: 'confirm'})))];
  }
}

if (!customElements.get('kaptain-panel')) customElements.define('kaptain-panel', KaptainPanel);
