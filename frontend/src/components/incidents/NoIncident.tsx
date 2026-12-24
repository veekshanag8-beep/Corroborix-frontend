import { SearchX } from 'lucide-react';
import { useSelection } from '../../hooks/selection';
import { Card } from '../common/Card';
import { Async, EmptyState, LoadingState } from '../common/States';

/** What an incident-scoped page shows before an incident is selected. */
export function NoIncident() {
  const { incidents } = useSelection();
  return (
    <Async state={incidents} what="incidents">
      {(list) =>
        list.length ? (
          <LoadingState label="Selecting incident…" />
        ) : (
          <Card>
            <EmptyState icon={<SearchX className="h-5 w-5" />} title="No incident recorded" description={incidents.notice ?? 'Nothing has crossed a detection threshold.'} />
          </Card>
        )
      }
    </Async>
  );
}
