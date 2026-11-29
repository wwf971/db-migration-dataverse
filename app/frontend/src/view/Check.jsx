// The tool Data check (doc/chk_impl_ui.md): whether the rows of a source table are in a target table,
// and the same. Its pages stand under /check; the databases, connections and pools it works on are
// the base resources, drawn by the pages the migration has for them (App.jsx).
//
//   /check                     the landing page: its graph on a canvas (Overview, of the tool check)
//   /check/plan                the check plans           /check/plan/{id}          one plan
//   /check/exec                the check executions      /check/exec/{id}          one execution
//   /check/exec/{id}/report    the report of an execution
//   /check/plan/{id}/scope/{scope}   a scope of a plan's own (scope/ScopeDetail.jsx)
import { observer } from 'mobx-react-lite';
import { pathSegmentList } from '../resource.js';
import { store } from '../store.js';
import { CheckExecDetail, CheckExecList, CheckReportDetail, checkExecDialogs } from './CheckExec.jsx';
import { CheckPlanDetail, CheckPlanList } from './CheckPlan.jsx';
import { checkPlanDialogs } from './CheckPlanDialog.jsx';
import { checkPlanDependDialogs } from './CheckPlanDepend.jsx';
import { checkPlanVersionDialogs } from './CheckPlanVersion.jsx';
import { Overview } from './Overview.jsx';
import { ScopeDetail } from '../scope/ScopeDetail.jsx';

export const checkDialogs = { ...checkPlanDialogs, ...checkPlanVersionDialogs, ...checkPlanDependDialogs, ...checkExecDialogs };

export const CheckView = observer(function CheckView() {
  const [, kind, id, sub, subId] = pathSegmentList(store.path);
  // a scope of a plan's own
  if (kind === 'plan' && id && sub === 'scope' && subId) return <ScopeDetail holder={id} id={subId} />;
  if (kind === 'plan') return id ? <CheckPlanDetail id={id} /> : <CheckPlanList />;
  if (kind === 'exec' && id && sub === 'report') return <CheckReportDetail id={id} />;
  if (kind === 'exec') return id ? <CheckExecDetail id={id} /> : <CheckExecList />;
  return <Overview tool="check" />;
});
