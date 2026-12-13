import { Plus } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { Button } from './ui/button';
import { usePermissions } from '../contexts/PermissionsContext';

export function KnowledgeHeaderActions() {
  const navigate = useNavigate();
  const { hasCapability } = usePermissions();

  const handleNew = () => {
    navigate('/knowledge/new');
  };

  if (!hasCapability('knowledge.create')) {
    return null;
  }

  return (
    <Button variant="display" onClick={handleNew} size="sm">
      <Plus className="w-4 h-4 mr-2" />
      New knowledge source
    </Button>
  );
}
