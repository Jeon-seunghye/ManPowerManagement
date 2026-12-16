import { Icon } from '../Icon'

// An isometric schematic of the two project spaces and their common allocation hub.
function Plate({x,y,r,h,amber=false,bright=false}:{x:number;y:number;r:number;h:number;amber?:boolean;bright?:boolean}) {
  const s=r*.46
  const edge=amber?'#ba9760':bright?'#64ddea':'#35819b'
  const key=amber?'amber':'blue'
  return <g transform={`translate(${x} ${y})`} stroke={edge} strokeWidth={bright?1.15:.8} strokeLinejoin="round">
    <path d={`M${-r} 0 0 ${s}V${s+h}L${-r} ${h}Z`} fill={`url(#${key}left)`}/>
    <path d={`M0 ${s} ${r} 0V${h}L0 ${s+h}Z`} fill={`url(#${key}right)`}/>
    <path d={`M${-r} 0 0 ${-s} ${r} 0 0 ${s}Z`} fill={`url(#${key}top)`}/>
    <path d={`M${-r+8} 0 0 ${-s+4} ${r-8} 0 0 ${s-4}Z`} fill="none" opacity=".45"/>
    <path d={`M${-r+5} 4 ${-r+24} 13M${r-18} 11 ${r-5} 5`} opacity=".8"/>
  </g>
}
function Bars() {
  return <g>{[{x:251,y:98,h:19},{x:276,y:86,h:37},{x:301,y:74,h:58}].map(({x,y,h})=><g key={x}>
    <path d={`M${x-12} ${y+5}l12 6 13-6v${-h}l-13-6-12 6Z`} fill="#18546b" stroke="#70cede" strokeWidth=".85"/>
    <path d={`M${x} ${y+11}l13-6v${-h}l-13 6Z`} fill="#1c8096" stroke="#74d8e1" strokeWidth=".7"/>
    <path d={`M${x-12} ${y+5-h}l12 6 13-6-13-6Z`} fill="#83dce5" stroke="#b8f7f6" strokeWidth=".9"/>
    {Array.from({length:Math.floor(h/6)},(_,i)=><path key={i} d={`M${x-11} ${y+1-i*6}l10 5m3 0 10-5`} stroke="#5eb7c6" opacity=".37" strokeWidth=".7"/>)}
  </g>)}</g>
}
export default function SystemArt(){
  const traces=['M28 172l52 24 57-26 22 10 55-25','M74 143l54 25 26-12 21 10 51-23',
    'M321 155l48 22 47-22 19 9 69-32','M334 145l39 18 32-15 28 13 60-28',
    'M226 170l-26 12v9l-51 24-36-17-37 17','M300 180l31 14 28-13 60 28 39-18',
    'M204 137l-52-24-49 23-34-16-46 21','M336 109l39-18 37 17 51-23']
  return <svg className="system-art" viewBox="0 0 560 249" role="img" aria-label="SI 사업과 연구과제의 투입률이 하나의 인력 허브로 연결되는 구조도">
    <defs>
      <linearGradient id="blueleft" x2="1" y2="1"><stop stopColor="#1c4358"/><stop offset="1" stopColor="#0e2839"/></linearGradient>
      <linearGradient id="blueright"><stop stopColor="#123747"/><stop offset="1" stopColor="#195365"/></linearGradient>
      <linearGradient id="bluetop" x2="1" y2="1"><stop stopColor="#27566a"/><stop offset=".5" stopColor="#1a3e52"/><stop offset="1" stopColor="#297489"/></linearGradient>
      <linearGradient id="amberleft"><stop stopColor="#514634"/><stop offset="1" stopColor="#322d27"/></linearGradient>
      <linearGradient id="amberright"><stop stopColor="#383329"/><stop offset="1" stopColor="#695633"/></linearGradient>
      <linearGradient id="ambertop"><stop stopColor="#534c3e"/><stop offset="1" stopColor="#705d3d"/></linearGradient>
      <radialGradient id="art-glow"><stop stopColor="#1d8593" stopOpacity=".18"/><stop offset="1" stopColor="#142a3c" stopOpacity="0"/></radialGradient>
      <pattern id="iso-grid" width="40" height="18.4" patternUnits="userSpaceOnUse"><path d="M0 0 40 18.4m0-18.4L0 18.4" fill="none" stroke="#3e627b" strokeOpacity=".36" strokeWidth=".65"/></pattern>
      <radialGradient id="grid-mask"><stop stopColor="white"/><stop offset=".64" stopColor="white" stopOpacity=".9"/><stop offset="1"/></radialGradient>
      <mask id="grid-fade"><ellipse cx="281" cy="151" rx="290" ry="101" fill="url(#grid-mask)"/></mask>
    </defs>
    <ellipse cx="270" cy="140" rx="267" ry="105" fill="url(#art-glow)"/>
    <rect x="0" y="30" width="560" height="219" fill="url(#iso-grid)" mask="url(#grid-fade)"/>
    <g fill="none" strokeWidth="1.1">{traces.map((d,i)=><path key={d} d={d} stroke={i===2||i===3?'#ab8f56':'#3e8596'} opacity={i<4?.95:.52}/>)}</g>
    {[[28,172],[504,132],[458,191],[23,141],[463,85],[76,215],[373,163],[152,113]].map(([x,y],i)=><ellipse key={x} cx={x} cy={y} rx="2.8" ry="1.5" fill={i===1?'#dbbc78':'#6ba5b4'}/>)}
    <Plate x={267} y={159} r={100} h={5}/><Plate x={267} y={146} r={86} h={9}/>
    <Plate x={267} y={130} r={86} h={7} bright/><Plate x={267} y={111} r={86} h={9}/>
    <Plate x={267} y={91} r={86} h={7} bright/>
    <g stroke="#67c4d4" opacity=".65" fill="none" strokeWidth=".7">
      <path d="m200 91 16 7 15-7 15 7m-39 2 14 6 16-7m52 12 16-7-15-7 14-7m-83-13 13 6 19-9"/>
      <path d="m239 67 21 10 13-6m27 40 16-7 12 5"/>
    </g><Bars/>
    <Plate x={89} y={150} r={38} h={6}/><Plate x={89} y={142} r={35} h={7} bright/>
    <g transform="matrix(.97 .45 -.97 .45 88 131)" color="#aff0f4"><Icon name="briefcase" size={23}/></g>
    <Plate x={449} y={130} r={38} h={6} amber/><Plate x={449} y={122} r={35} h={7} amber/>
    <g transform="matrix(.97 .45 -.97 .45 448 111)" color="#ffdda1"><Icon name="flask" size={23}/></g>
    <g stroke="#678596" strokeWidth=".8" fill="none"><path d="M88 119v-14l-14-10H30"/><path d="M450 99V85l12-10h54"/><path d="M320 29l20-13h46"/></g>
    <g fontFamily="var(--font-mono)" fontSize="8" letterSpacing="1.3"><text x="30" y="89" fill="#94bbc6">SI / 사업</text>
      <text x="461" y="68" fill="#ceb381">R&amp;D / 연구</text><text x="341" y="10" fill="#6f9cad" fontSize="7">CORE NODE</text></g>
    <g fill="#81c0ca"><circle cx="88" cy="119" r="1.7"/><circle cx="450" cy="99" r="1.7"/></g>
  </svg>
}
