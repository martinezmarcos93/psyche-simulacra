# ADR-002 — El mundo solo depende de su configuración

- **Fecha:** 2026-12-29
- **Estado:** implementada en `feat/aislamiento-simulacion`, pendiente de merge

## Regla

La historia de un mundo depende de su población, su semilla y los parámetros de
`core/runtime/aislamiento.py` (`PARAMETROS`). Nada más puede cambiarla.

## Qué la rompía

| Canal | Efecto | Cierre |
|---|---|---|
| Fichas del vault al reanudar | Pisaban nombre, edad, ánimo y arquetipos | El vault es solo de salida; se quitó `obsidian/reader.py` |
| Checkpoint JSON parcial | Reanudar perdía sueños, azar y el estado de Edén | Archivo `.estado` con la copia exacta |
| Autoguardado a mitad del tick | Al reanudar se repetía un día | Se guarda entre ticks |
| Ctrl+C o error a mitad del tick | Quedaba un guardado inconsistente | Ctrl+C termina el tick; un corte a medias no se guarda |
| Dos guardados del mismo día | Se elegía uno al azar | Gana el último |
| `hash()` y conjuntos de Python | Misma semilla, otra historia | `PYTHONHASHSEED=0` antes de arrancar |
| Texto y valores de la Zona Liminal | Entraban a la memoria y a los arquetipos | Listas cerradas, topes y sin texto libre |

## Decisiones

- **Copia exacta con pickle y lista cerrada de clases**, en vez de completar el JSON
  a mano: hay más de quince generadores de azar y cada mecanismo nuevo podría
  olvidarse. El JSON queda para leer y como respaldo aproximado, con aviso.
- **La copia exacta vale solo para el mismo código de `core/`.** Con otro motor la
  historia sería distinta de todos modos.
- **Se fija `PYTHONHASHSEED=0` en vez de reemplazar `hash()`**, para que las corridas
  ya publicadas con ese valor se sigan repitiendo exactas.
- **La Zona Liminal queda como excepción elegida:** apagada por defecto. Encendida,
  otra simulación influye en esta (mitos y encuentros) y la corrida no es repetible.

## Límites

- El contenido de fábrica (arquetipos de Jung, nombres griegos, símbolos oníricos) es
  diseño del modelo, no un dato externo. Hay que declararlo al presentar resultados.
- Entre versiones distintas de Python o numpy no se garantiza el mismo resultado.
