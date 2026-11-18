// The trees the side panel lays under a kind that has one (hasTree in the graph), by the kind:
// the panel itself knows no tool (view/Side.jsx, doc/dmt_impl_ui_side.md#the-tree-of-a-kind).
// Each is drawn with { node, isFolded, onFoldedChange }: its head is a folder the panel folds.
import { AccountTree, PoolTree } from './ConnectionTree.jsx';
import { QueryTree, TsqlTree } from './Sql2FetchXmlTree.jsx';

export const SIDE_TREE_BY_KIND = { sql2fetchxml: QueryTree, tsql2csharp: QueryTree, tsql2javascript: QueryTree, 'tsql-list': TsqlTree, connection: AccountTree, pool: PoolTree };
