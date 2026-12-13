export function resolveRelativePath(p,b){try{return new URL(p,b).href}catch{return p}}
