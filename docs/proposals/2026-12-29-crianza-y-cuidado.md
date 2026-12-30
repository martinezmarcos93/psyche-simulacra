# Plan: crianza y cuidado

**Fecha:** 2026-12-29 · **Estado:** etapas 0 y 1 implementadas (rama `feat/cuidado`); el resto, sin empezar.

**Objetivo:** que haya generaciones: nacidos que lleguen a los 16 años, tengan hijos y
hereden cultura. Hoy, 0 de 63 nacidos en tres mundos pasaron de los 9 años.

## Qué muestran los datos

1. **La orfandad explica una parte menor.** Solo 17 de 63 nacidos murieron el mismo día que
   su último progenitor (±1 día); los otros 46 tenían al menos un padre vivo.
2. **El problema es la mortalidad de todos.** En los dos mundos con más nacimientos muere por
   año el 21-25 % de los nacidos y el 23-25 % de los fundadores. A ese ritmo, solo 2-4 de cada
   100 llegarían a los 16, aun con una crianza perfecta.
3. **Mueren de sed al lado del agua.** En dos corridas de 90 días (100 personas, semillas 1 y 2)
   hubo 11 muertes por sed: las 11 con agua en su hexágono o en el vecino, y las 11 en un
   episodio disociativo. En ese estado `decide_action` ignora la sed
   (`core/agents/agent.py`, bloque «Disociación por sombra»), la sed sostiene la ansiedad y la
   ansiedad sostiene el episodio. Dejándoles beber en una prueba en memoria: 0 de 11.
4. **Hay personas congeladas (bug).** Pisar un hexágono liminal enciende `in_liminal`
   (`agent_core.py`, `_process_liminal_hex_effects`) y nada lo apaga; `on_tick` saltea a quien
   lo tiene. Deja de moverse, comer y beber, y figura vivo hasta que algo lo mata. En 90 días
   les pasó a 5 y a 3 personas. En los mundos de diciembre, de 10 a 16 por mundo terminaron
   inmóviles 20 días o más, lo que es compatible con esto. Zephyra no es una de ellas.
5. **Los niños viven solos.** En 340 días con 24 nacidos, casi todos pasaron más del 95 % de los
   días sin ningún padre en su hexágono.

**No se sabe:** de qué murieron los 46 con padre vivo. Murieron en tandas, lo que sugiere
catástrofes; en la única base con varios casos (Simulacion_06) fueron sequía 6, invierno 4,
orfandad 2 y sed 1. La etapa 1 lo mide.

## Primeros datos con las etapas 0 y 1

- **Congelados:** antes, 8 personas en dos corridas de 90 días pasaron entre 13 y 83 medianoches
  en un hexágono liminal; ahora, 6 personas con 1 o 2 cada una.
- **Nacidos:** en 400 días (semilla 1) nacieron 26 y los 26 siguen vivos. Tuvieron un progenitor
  cerca (mismo hexágono o vecino) el 1,8 % de los días, un adulto con vínculo el 3,4 % y
  cualquier adulto el 26,6 %. Para ver de qué mueren hacen falta corridas más largas.
- **Sed junto al agua:** sigue igual (7 muertes en las dos corridas de 90 días). Es la etapa 2.

## Etapas

Cada una es una rama y se puede descartar sin tocar las otras.

### 0. Corregir el congelamiento
- Separar dos significados que hoy comparten `in_liminal`: «está de viaje en otra simulación»
  (se suspende) y «está parado en un hexágono liminal» (sigue viviendo, con sus efectos).
- **Listo cuando:** un test muestra que quien entra a un hexágono liminal puede salir, y que
  un viajero de la red sigue suspendido.
- Cambia la historia de las semillas ya corridas. Las corridas viejas se repiten con `6304fb4`
  (o con la versión que las generó).

### 1. Registrar la vida de los nacidos
- Un archivo `cohortes.csv` por corrida: nacimiento, muerte, causa, edad, días con un cuidador
  cerca y muerte de cada progenitor. Solo observa.
- **Listo cuando:** la historia con y sin el registro es idéntica.

### 2. Cuidado (el mecanismo central)
- Regla única: quien no puede valerse (menor de 15 o en crisis disociativa) puede ser cuidado
  por alguien cercano con vínculo suficiente. El cuidador se acerca y comparte agua y comida, a
  costa de su propio tiempo y cansancio.
- El niño sigue a su cuidador en vez de caminar al azar, cada vez menos hasta los 15.
- Quién cuida sale del vínculo, los rasgos y los arquetipos, no de una lista ni del sexo. Puede
  haber negligencia.
- Parámetro `CUIDADO_ENABLED`, apagado por defecto, declarado en `aislamiento.py` y en el panel.
- **Listo cuando:** apagado, la historia no cambia; encendido, en 5 semillas de 90 días bajan
  las muertes por sed junto al agua y sube el tiempo acompañado de los niños.

### 3. Adopción en lugar de muerte por orfandad
- Al morir ambos padres, el niño busca otro cuidador: primero parientes, después la tribu.
- Sin cuidador no muere en el acto: queda expuesto a hambre, sed y clima.
- Se guarda como vínculo de crianza, aparte del linaje de sangre.
- **Listo cuando:** un huérfano con tribu sobrevive al día y uno aislado queda sin cuidador.

### 4. Aprender de quien cría
- Hoy la herencia psicológica ocurre al nacer. Sumar transmisión diaria y lenta de saberes,
  léxico y mitos desde el cuidador, para comparar hijos de sangre e hijos de crianza.
- Se hace solo si la etapa 5 muestra que hay adultos nacidos en el mundo.

### 5. Experimento
- Con y sin cuidado, 10 semillas cada uno, 1.080 días. Se compara la mortalidad anual de los
  nacidos, con su margen de error.
- Meta: menos del 5 % anual, que equivale a que 44 de cada 100 lleguen a los 16. Si no se llega,
  `cohortes.csv` dice qué causa atacar después.
- Si se llega, 3 semillas de 6.800 días para ver nietos. Cada mundo así tardó unas 3 horas.

## Riesgos
- **Superpoblación:** el motor corta los nacimientos en 150 habitantes. Si baja la mortalidad se
  va a llegar a ese tope, y hay que mirarlo antes de interpretar resultados.
- **Que todos se salven:** si el cuidado es gratis, la crisis psíquica pierde consecuencias. Por
  eso cuesta tiempo y cansancio, y puede faltar.
- **Rendimiento:** buscar cuidador solo entre quienes están en el mismo hexágono o en el vecino.

## Decisiones de Marcos (29/12)
1. El arreglo del congelamiento va activado para todas las corridas.
2. Quien está en crisis sigue muriendo de sed si nadie lo cuida: el vínculo es lo que salva.
3. `CUIDADO_ENABLED` arranca apagado hasta tener la etapa 5.
