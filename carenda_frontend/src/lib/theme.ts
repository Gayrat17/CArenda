/**
 * Runs in <head>, before the first paint. Telegram's own script comes later, but its colours are
 * already in the launch address, or in the session once that script has run. The rule for "dark"
 * is the one Telegram uses.
 */
export const LOOK_SCRIPT = `(function(){try{
var t=sessionStorage.getItem("__telegram__themeParams")||new URLSearchParams(location.hash.slice(1)).get("tgWebAppThemeParams");
var c=String(JSON.parse(t||"{}").bg_color||"").replace("#","");
if(c.length===3)c=c.replace(/./g,"$&$&");
var n=parseInt(c,16),r=n>>16,g=n>>8&255,b=n&255;
if(c.length===6&&Math.sqrt(.299*r*r+.587*g*g+.114*b*b)<120)document.documentElement.dataset.look="dark";
}catch(e){}})()`;

/** Puts Telegram's present look on the page. */
export function applyLook(): void {
  document.documentElement.dataset.look = window.Telegram?.WebApp?.colorScheme === "dark" ? "dark" : "light";
}
