import { Link } from 'react-router-dom';
import { Card } from '../components/common/Card';
import { EmptyState } from '../components/common/States';

export function NotFoundPage() {
  return (
    <Card>
      <EmptyState
        title="Page not found"
        action={
          <Link to="/" className="text-xs text-accent hover:underline">
            Back to overview
          </Link>
        }
      />
    </Card>
  );
}
