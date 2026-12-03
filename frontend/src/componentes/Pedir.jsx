import { useState } from 'react'
import { api, leerError, listarTodos } from '../api.js'
import { useCarga } from '../hooks.js'
import { Aviso, Campo, Estado, dinero } from './Ui.jsx'

export const LECHES = [
  { valor: 'ninguna', etiqueta: 'Sin leche' },
  { valor: 'deslactosada', etiqueta: 'Deslactosada' },
  { valor: 'entera', etiqueta: 'Entera' },
  { valor: 'semidescremada', etiqueta: 'Semidescremada' },
  { valor: 'almendras', etiqueta: 'De almendras' },
]
export const etiquetaLeche = (v) => LECHES.find((l) => l.valor === v)?.etiqueta ?? v

const PASOS = ['Elige tus cafés', 'Leche y azúcar', 'Confirmar']

function Pasos({ paso }) {
  return (
    <ol className="pasos" aria-label="Progreso del pedido">
      {PASOS.map((t, i) => (
        <li key={t} className={i + 1 === paso ? 'actual' : i + 1 < paso ? 'hecho' : ''}
            aria-current={i + 1 === paso ? 'step' : undefined}>
          <span>{i + 1}</span> {t}
        </li>
      ))}
    </ol>
  )
}

// Paso 1: tarjetas de café con selector de cantidad; se pueden combinar varios tipos.
function PasoCafes({ cafes, cantidades, setCantidad }) {
  return (
    <div className="menu">
      {cafes.map((c) => {
        const n = cantidades[c.id] || 0
        const max = c.disponible
        const quedan = max - n  // lo que queda después de lo que ya elegiste
        return (
          <div key={c.id} className={`cafe-tarjeta${n > 0 ? ' elegido' : ''}${max === 0 ? ' agotado-tarjeta' : ''}`}>
            <div>
              <h3>{c.nombre}</h3>
              <p className="precio">{dinero(c.precio)}</p>
              <p className="nota">{max === 0 ? <span className="agotado">Agotado</span>
                : quedan === 0 ? <span className="agotado">Quedan 0</span>
                : `Quedan ${quedan}`}</p>
            </div>
            <div className="cantidad" role="group" aria-label={`Cantidad de ${c.nombre}`}>
              <button type="button" className="btn" aria-label={`Quitar un ${c.nombre}`}
                      disabled={n === 0} onClick={() => setCantidad(c.id, n - 1)}>−</button>
              <output aria-live="polite">{n}</output>
              <button type="button" className="btn" aria-label={`Agregar un ${c.nombre}`}
                      disabled={n >= max} onClick={() => setCantidad(c.id, n + 1)}>+</button>
            </div>
          </div>
        )
      })}
    </div>
  )
}

const SIN_EXTRAS = { leche: 'ninguna', azucar: false }

// Paso 2: cada taza lleva su propia leche y su azúcar, así dos americanos
// del mismo pedido pueden ser distintos (uno con leche entera y azúcar, otro solo).
function PasoExtras({ elegidos, tazas, setTaza, copiarPrimera }) {
  return (
    <div className="extras">
      <p className="nota">Elige la leche y el azúcar de cada taza.</p>
      {elegidos.map((c) => (
        <fieldset key={c.id} className="cafe-extras">
          <legend>{c.nombre}</legend>
          {(tazas[c.id] ?? []).map((t, i) => (
            <div key={i} className="taza">
              <span className="taza-nombre">Taza {i + 1}</span>
              <label className="campo-chico">
                <span className="solo-lector">Leche de la taza {i + 1} de {c.nombre}</span>
                <select value={t.leche} onChange={(e) => setTaza(c.id, i, { leche: e.target.value })}>
                  {LECHES.map((l) => <option key={l.valor} value={l.valor}>{l.etiqueta}</option>)}
                </select>
              </label>
              <div className="grupo-opciones" role="radiogroup" aria-label={`Azúcar de la taza ${i + 1} de ${c.nombre}`}>
                {[[true, 'Con azúcar'], [false, 'Sin azúcar']].map(([v, txt]) => (
                  <label key={txt} className={`opcion${t.azucar === v ? ' elegida' : ''}`}>
                    <input type="radio" name={`azucar-${c.id}-${i}`} checked={t.azucar === v}
                           onChange={() => setTaza(c.id, i, { azucar: v })} />
                    {txt}
                  </label>
                ))}
              </div>
            </div>
          ))}
          {(tazas[c.id] ?? []).length > 1 && (
            <button type="button" className="enlace" onClick={() => copiarPrimera(c.id)}>
              Usar lo de la taza 1 en todas las de {c.nombre}
            </button>
          )}
        </fieldset>
      ))}
    </div>
  )
}

// Junta las tazas idénticas del mismo café en una línea: [{cafe, cantidad, leche, azucar}].
function agruparTazas(elegidos, tazas) {
  const lineas = []
  for (const c of elegidos) {
    const grupos = new Map()
    for (const t of tazas[c.id] ?? []) {
      const clave = `${t.leche}|${t.azucar}`
      grupos.set(clave, { cafe: c, cantidad: (grupos.get(clave)?.cantidad ?? 0) + 1, ...t })
    }
    lineas.push(...grupos.values())
  }
  return lineas
}

/** Flujo para pedir: 1) cafés (varios a la vez) → 2) leche y azúcar → 3) confirmar. */
export default function Pedir({ usuario, onTerminar }) {
  const menu = useCarga(() => listarTodos('/inventario/?activo=true'), [])
  const [paso, setPaso] = useState(1)
  const [cantidades, setCantidades] = useState({})
  const [tazas, setTazas] = useState({}) // por café: una entrada { leche, azucar } por taza
  const [nombre, setNombre] = useState(usuario?.username ?? '')
  const [err, setErr] = useState({ general: '', campos: {} })
  const [enviando, setEnviando] = useState(false)

  const cafes = (menu.datos ?? []).map((c) => ({ ...c, disponible: c.stock }))

  const elegidos = cafes.filter((c) => cantidades[c.id] > 0)
  const totalCafes = elegidos.reduce((s, c) => s + cantidades[c.id], 0)
  const subtotal = elegidos.reduce((s, c) => s + Number(c.precio) * cantidades[c.id], 0)

  const setCantidad = (id, n) => {
    n = Math.max(0, n)
    setCantidades((q) => ({ ...q, [id]: n }))
    // Siempre hay una taza (con sus opciones) por cada unidad elegida.
    setTazas((t) => {
      const actual = t[id] ?? []
      return { ...t, [id]: n <= actual.length ? actual.slice(0, n)
        : [...actual, ...Array.from({ length: n - actual.length }, () => ({ ...SIN_EXTRAS }))] }
    })
  }
  const setTaza = (id, i, cambio) =>
    setTazas((t) => ({ ...t, [id]: t[id].map((x, j) => (j === i ? { ...x, ...cambio } : x)) }))
  const copiarPrimera = (id) =>
    setTazas((t) => ({ ...t, [id]: t[id].map(() => ({ ...t[id][0] })) }))
  const lineas = agruparTazas(elegidos, tazas)

  async function confirmar() {
    setEnviando(true); setErr({ general: '', campos: {} })
    try {
      const body = {
        nombre_cliente: nombre,
        lineas: lineas.map(({ cafe, cantidad, leche, azucar }) => ({ cafe: cafe.id, cantidad, leche, azucar })),
      }
      const pedido = await api('/pedidos/', { method: 'POST', body })
      let restantes = {}
      try {  // existencias que quedan después de este pedido
        restantes = Object.fromEntries((await listarTodos('/inventario/?activo=true')).map((c) => [c.id, c.stock]))
      } catch { /* el ticket se muestra igual sin esta sección */ }
      onTerminar({ pedido, restantes })
    } catch (ex) {
      setErr(leerError(ex))
    } finally {
      setEnviando(false)
    }
  }

  const errorCampos = Object.entries(err.campos).filter(([k]) => k !== 'nombre_cliente').map(([, v]) => v).join(' ')

  return (
    <section className="tarjeta asistente">
      <div className="encabezado-seccion">
        <h2>Haz tu pedido</h2>
      </div>
      <Pasos paso={paso} />

      <Estado cargando={menu.cargando} error={menu.error} onReintentar={menu.recargar}
              vacio={cafes.length === 0} textoVacio="Por ahora no hay cafés disponibles.">
        {paso === 1 && <PasoCafes cafes={cafes} cantidades={cantidades} setCantidad={setCantidad} />}
        {paso === 2 && (
          <PasoExtras elegidos={elegidos} tazas={tazas} setTaza={setTaza} copiarPrimera={copiarPrimera} />
        )}
        {paso === 3 && (
          <div className="confirmacion">
            <Aviso tipo="error">{err.general || errorCampos}</Aviso>
            <ul className="resumen">
              {lineas.map((l) => (
                <li key={`${l.cafe.id}|${l.leche}|${l.azucar}`}>
                  <span>
                    {l.cantidad} × {l.cafe.nombre}
                    <small className="detalle">{etiquetaLeche(l.leche)} · {l.azucar ? 'con azúcar' : 'sin azúcar'}</small>
                  </span>
                  <span>{dinero(Number(l.cafe.precio) * l.cantidad)}</span>
                </li>
              ))}
            </ul>
            <Campo etiqueta="Nombre para el pedido" error={err.campos.nombre_cliente}>
              <input value={nombre} maxLength={100} onChange={(e) => setNombre(e.target.value)} required />
            </Campo>
          </div>
        )}

        <div className="pie-asistente">
          <div className="resumen-pie" aria-live="polite">
            {totalCafes === 0 ? <p className="detalle-pie">Aún no has elegido ningún café.</p> : (
              <>
                <p className="subtotal">Subtotal {dinero(subtotal)}
                  <small>{totalCafes} {totalCafes === 1 ? 'café' : 'cafés'}{totalCafes > 5 && ' · mayorista'}</small>
                </p>
                <p className="detalle-pie">+16 % impuesto, −10 % descuento</p>
              </>
            )}
          </div>
          <div className="acciones">
            {paso > 1 && <button className="btn" onClick={() => setPaso(paso - 1)} disabled={enviando}>← Atrás</button>}
            {paso < 3
              ? <button className="btn primario" onClick={() => setPaso(paso + 1)} disabled={totalCafes === 0}>Siguiente →</button>
              : <button className="btn primario" onClick={confirmar} disabled={enviando || totalCafes === 0}>
                  {enviando ? 'Enviando…' : 'Confirmar pedido'}
                </button>}
          </div>
        </div>
      </Estado>
    </section>
  )
}
