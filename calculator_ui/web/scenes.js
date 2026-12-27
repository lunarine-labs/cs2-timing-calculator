// Small, original skyline illustrations for the seven map selector backgrounds.
const palettes = {
  de_mirage: ['#60778f', '#edac71', '#ffda97', '#945645', '#522f32'],
  de_inferno: ['#657ca5', '#f9a377', '#ffcf88', '#a85b49', '#593442'],
  de_nuke: ['#3a628b', '#8ebed9', '#ffc887', '#4b7293', '#2a4361'],
  de_anubis: ['#467e99', '#e6b884', '#ffe7ab', '#b87545', '#593b34'],
  de_ancient: ['#306477', '#bad2a1', '#ffe2a7', '#568266', '#123f3f'],
  de_dust2: ['#45718a', '#eca471', '#ffeab4', '#ac7259', '#5c4142'],
  de_overpass: ['#526f91', '#ecb3a1', '#ffe3b0', '#826775', '#493a54'],
};
const palm = `<g fill="currentColor"><path d="M1 1Q-4 16 1 55H-4Q-6 27-1 1M0 2Q-18-6-20 17L-11 8-14 9-8 5-8 7ZM0 2Q11-3 18 14L15 12 10 7 11 10Z M1 0Q6-13 23-8L15-6 16-4 11-5 12-3ZM0 1Q-27-4-25 7L-17 4-16 6-13 3-12 5-7 2ZM1 1Q-13-18-18-6L-9-5-12-8ZM0 1Q-2-12 8-14L6-10 8-11Z"/></g>`;
const tower = `<path d="M-8 0v-46h-1v-4h2v-3h2v3h3v-11h4v11h3v-3h2v3h2v4H8V0"/><path d="M0-61v-6m-5 28H5" stroke="currentColor"/><path d="M-6-45H0v37h-6" fill="#ffcf8e" opacity=".55"/><path d="M2-45h4v12H2" fill="#251d26" opacity=".5"/>`;
export function skyline(level) {
  const [blue, sky, sun, wall, ink] = palettes[level];
  const desert = level === 'de_mirage' || level === 'de_dust2' || level === 'de_anubis';
  const rows = Array.from({ length: 17 }, (_, i) => {
    const x = i * 21 - 2,
      y = 42 + ((i * 71) % 23),
      w = 22 + (i % 7);
    return `<g transform="translate(${x} ${y})"><path fill="${wall}" d="M0 51V2h${w}v49Z"/><path fill="${ink}" opacity=".53" d="M0 2h7v49H0M10 7h3v6h-3M16 7h3v6h-3M11 18h3v7h-3"/><path fill="${sun}" opacity=".55" d="M7 2h${w - 7}v1.3H7Z"/>${level === 'de_inferno' ? '<path d="M-2 2 11-9 25 2Z"/>' : ''}</g>`;
  }).join('');
  const central = {
    de_mirage: `<g transform="translate(227 76) scale(.93)" fill="${wall}">${tower}</g><g transform="translate(168 60) scale(.56)" opacity=".7">${tower}</g><path fill="${sun}" d="M182 55a15 15 0 0 1 30 0"/><path d="M191 55a11 15 0 0 1 21 0"/>`,
    de_inferno: `<path d="M185 72V30l9-24 9 24v42m-9-67V1" stroke="currentColor"/><circle cx="194" cy="37" r="4" fill="${sun}"/><path d="M219 59v-9q11-28 25 0v9Z"/>`,
    de_dust2: `<path d="M187 61V44a21 21 0 0 1 42 0v17M208 29V17" stroke="currentColor"/><g transform="translate(237 62) scale(.7)">${tower}</g>`,
    de_anubis: `<path d="M153 66 206 11l57 55Z"/><path fill="${sun}" opacity=".7" d="M153 66 206 11l-3 55Z"/><path d="M236 76V22l4-9 5 9v54"/>`,
    de_ancient: `<path d="M147 65v-7h8v-9h8v-8h8v-8h8v-6h11V15h30v12h11v6h9v9h8v9h8v10h9v5Z"/><path fill="${sun}" opacity=".65" d="M188 62l13-33h6l6 33"/><path d="M200 28v-8h9v8" fill="${ink}"/>`,
    de_nuke: `<path d="M166 77q17-40 11-57h39q-7 26 10 57m2 0q12-27 8-45h26q-4 18 8 45"/><path d="M174 60q11-29 6-39h12l-3 39" fill="${sun}" opacity=".55"/><path d="M208 17q-17-11-5-20" stroke="white" stroke-width="12" opacity=".3"/>`,
    de_overpass: `<path d="M0 43 317 19v11L0 50M167 39h9v51h-9M230 29h10v58h-10"/><path d="M100 39 290 21m-84 3V13l-7-2m59 11V9l-8-2" stroke="currentColor" fill="none"/>`,
  }[level];
  return `<svg viewBox="0 0 310 96" width="100%" height="100%" preserveAspectRatio="xMidYMid slice">
    <defs><linearGradient id="sky" x1=".3" y1="0" x2=".4" y2=".76"><stop stop-color="${blue}"/><stop offset=".7" stop-color="${sky}"/><stop offset="1" stop-color="${sun}"/></linearGradient>
    <linearGradient id="fade"><stop stop-color="#111821" stop-opacity=".94"/><stop offset=".53" stop-color="#0a1723" stop-opacity=".45"/><stop offset="1" stop-color="#0e1922" stop-opacity="0"/></linearGradient></defs>
    <path fill="url(#sky)" d="M0 0h310v96H0Z"/>
    <circle cx="188" cy="33" r="21" fill="${sun}" opacity=".96"/>
    <path fill="#ffe6ad" opacity=".28" d="M135 20h55l-25-4Zm59 5 78-7-46 1-7 3ZM72 35h102l-32-4-10-2Z"/>
    <path fill="${wall}" opacity=".48" d="M98 50 153 28l37 25 52-22 47 11 22-11v55H98Z"/>
    <g style="color:${ink}" fill="${wall}">${central}${rows}</g>
    <g fill="${ink}" style="color:${ink}">
    <path d="M0 80h125l29-10h28v15h11V72h26v8h12V69h25V54h30v5h27v40H0Z"/>
    ${desert || level === 'de_ancient' ? `<g transform="translate(258 22) scale(1.45)">${palm}</g><g transform="translate(145 40) scale(1.1)">${palm}</g><g transform="translate(159 54) scale(.6)">${palm}</g>` : ''}
    <path d="M53 12Q196 70 313 19M90 13Q225 70 313 28M251 70V37m-4 2h9" fill="none" stroke="currentColor" stroke-width=".8"/>
    <path d="m151 22 3 1 3-2m4 5 3 1 3-2" fill="none" stroke="currentColor" stroke-width="1.1"/>
    </g><path fill="url(#fade)" d="M0 0h310v96H0Z"/></svg>`;
}
