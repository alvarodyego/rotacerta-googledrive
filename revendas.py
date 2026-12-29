"""
As revendas do Rota Certa. Cada uma tem o proprio site dentro de docs/:
Araguaina na raiz, porque e' o link que os motoristas ja' usam, e as outras na
pasta com o nome delas. O seletor de revenda fica em docs/acesso.js, que tem a
mesma lista de pastas (como docs/app.js e docs/sw.js).

O numero do romaneio se repete entre as revendas (103 vezes so' em dezembro de
2026, entre Araguaina e Guarai). Por isso, no Firestore, o dia das outras leva
o codigo da revenda no fim (2026-12-29_3675): sem isso, excluir ou trocar uma
rota de Guarai mexeria na de Araguaina.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Revenda:
    codigo: str
    nome: str
    pasta: str  # dentro de docs/; "" = raiz
    supervisor: str  # quem aparece no botao de aviso da rota
    motorista_min: int  # numeros oferecidos na troca de motorista
    motorista_max: int
    # De onde sai o caminhao. Araguaina usa as Variables do GitHub.
    origem: tuple[float, float] | None = None

    def dia_banco(self, iso: str) -> str:
        return f"{iso}_{self.codigo}" if self.pasta else iso


ARAGUAINA = Revenda("3674", "Araguaína", "", "400", 720, 731)
# Origens APROXIMADAS: o cadastro das unidades nao tem coordenada. Guarai esta'
# no centro da cidade; Araguatins, na Av. Araguaia perto do numero 1788.
GUARAI = Revenda("3675", "Guaraí", "guarai", "200", 780, 786, (-8.836716, -48.513202))
ARAGUATINS = Revenda("2737", "Araguatins", "araguatins", "300", 700, 706, (-5.6462, -48.1168))
OUTRAS = (GUARAI, ARAGUATINS)
POR_CODIGO = {r.codigo: r for r in (ARAGUAINA, *OUTRAS)}
