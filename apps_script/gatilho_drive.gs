/**
 * Despertador do RotaCerta (Google Apps Script).
 *
 * O agendamento do GitHub ("schedule") perde ou atrasa em horas a maioria
 * das execucoes. Este script roda nos servidores do Google a cada 5 minutos
 * e, de 10 em 10, manda o GitHub rodar o workflow (workflow_dispatch), que
 * confere se ha' Pedidos novos no SharePoint e envia as confirmacoes de
 * entrega. Sem novidade, o robo termina sem mudar nada.
 *
 * O token do GitHub NAO fica neste arquivo: ele vai em
 * Configuracoes do projeto > Propriedades do script > GITHUB_TOKEN.
 */
const REPO = 'alvarodyego/rotacerta-googledrive';
const WORKFLOW = 'publicar.yml';
const HORA_INICIO = 5;  // so acorda das 5h...
const HORA_FIM = 23;    // ...ate 23h59 (horario de Araguaina)
const INTERVALO_MIN = 10;

// O nome antigo foi mantido porque o gatilho ja' instalado chama esta funcao.
function conferirPasta() {
  const agora = Date.now();
  const hora = Number(Utilities.formatDate(new Date(agora), 'America/Araguaina', 'H'));
  if (hora < HORA_INICIO || hora > HORA_FIM) return;

  const props = PropertiesService.getScriptProperties();
  // Folga de 1 minuto: o gatilho de 5 minutos nao e' pontual.
  const passou = agora - Number(props.getProperty('ULTIMO_CHAMADO') || 0);
  if (passou < (INTERVALO_MIN - 1) * 60 * 1000) return;

  const token = props.getProperty('GITHUB_TOKEN');
  if (!token) throw new Error('Falta a propriedade GITHUB_TOKEN nas configuracoes do projeto.');
  const resposta = UrlFetchApp.fetch(
    `https://api.github.com/repos/${REPO}/actions/workflows/${WORKFLOW}/dispatches`,
    {
      method: 'post',
      contentType: 'application/json',
      headers: { Authorization: 'Bearer ' + token, Accept: 'application/vnd.github+json' },
      payload: JSON.stringify({ ref: 'main' }),
      muteHttpExceptions: true,
    });
  if (resposta.getResponseCode() === 204) {
    props.setProperty('ULTIMO_CHAMADO', String(agora));
    console.log('GitHub acionado.');
  } else {
    // Nao grava a marca: tenta de novo em 5 minutos.
    console.error('GitHub recusou: ' + resposta.getResponseCode() + ' ' + resposta.getContentText());
  }
}

/** Rode UMA vez, a mao, para ligar o despertador de 5 em 5 minutos. */
function instalarGatilho() {
  ScriptApp.getProjectTriggers().forEach(t => ScriptApp.deleteTrigger(t));
  ScriptApp.newTrigger('conferirPasta').timeBased().everyMinutes(5).create();
  conferirPasta();
}
