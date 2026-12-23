// The tool Migration check (doc/chk_impl_ui.md): whether the rows of a source table are in a target table,
// and the same. Its pages stand under /check; the databases, connections and pools it works on are
// the base resources, drawn by the pages the migration has for them (App.jsx).
//
//   /check                     the landing page: its graph on a canvas (Overview, of the tool check)
//   /check/plan                the check plans           /check/plan/{id}          one plan
//   /check/exec                the check executions      /check/exec/{id}          one execution
//   /check/exec/{id}/report    the report of an execution (CheckReport.jsx)
//   /check/report              the reports read from files   /check/report/{key}       one, as it was written
//   /check/report/{key}/exec   the execution as it was, when the file of the report holds it
//   /check/plan/{id}/scope/{scope}   a scope of a plan's own (scope/ScopeDetail.jsx)
//   /check/plan/{id}/table           the tables of a plan's own   /check/plan/{id}/table/{table}   one of them
import { observer } from 'mobx-react-lite';
import { pathSegmentList } from '../resource.js';
import { store } from '../store.js';
import { CheckExecDetail, CheckExecList, checkExecDialogs } from './CheckExec.jsx';
import { CheckReportView, checkReportDialogs } from './CheckReport.jsx';
import { checkRunLogDialogs } from './CheckRunLog.jsx';
import { CheckPlanDetail, CheckPlanList } from './CheckPlan.jsx';
import { checkPlanDialogs } from './CheckPlanDialog.jsx';
import { checkPlanDependDialogs } from './CheckPlanDepend.jsx';
import { CheckPlanTableDetail, CheckPlanTableList, checkPlanTableDialogs } from './CheckPlanTable.jsx';
import { checkPlanVersionDialogs } from './CheckPlanVersion.jsx';
import { checkInputImportDialogs } from './CheckInputImport.jsx';
import { checkPlanComposeDialogs } from './CheckPlanCompose.jsx';
import { checkRunFolderDialogs } from './CheckRunFolder.jsx';
import { checkExcelExportDialogs } from './CheckExcelExport.jsx';
import { Overview } from './Overview.jsx';
import { ScopeDetail } from '../scope/ScopeDetail.jsx';

export const checkDialogs = { ...checkPlanDialogs, ...checkPlanVersionDialogs, ...checkPlanDependDialogs, ...checkPlanTableDialogs, ...checkExecDialogs, ...checkReportDialogs, ...checkRunLogDialogs, ...checkInputImportDialogs, ...checkPlanComposeDialogs, ...checkRunFolderDialogs, ...checkExcelExportDialogs };

export const CheckView = observer(function CheckView() {
  const [, kind, id, sub, subId] = pathSegmentList(store.path);
  // a scope of a plan's own
  if (kind === 'plan' && id && sub === 'scope' && subId) return <ScopeDetail holder={id} id={subId} />;
  // a table of a plan's own, and the list of them
  if (kind === 'plan' && id && sub === 'table') return subId ? <CheckPlanTableDetail id={id} table={subId} /> : <CheckPlanTableList id={id} />;
  if (kind === 'plan') return id ? <CheckPlanDetail id={id} /> : <CheckPlanList />;
  if ((kind === 'exec' && id && sub === 'report') || kind === 'report') return <CheckReportView kind={kind} id={id} sub={sub} />;
  if (kind === 'exec') return id ? <CheckExecDetail id={id} /> : <CheckExecList />;
  return <Overview tool="check" />;
});
