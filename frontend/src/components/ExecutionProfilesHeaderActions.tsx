import { Button } from '@/components/ui/button';
import { Plus } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { usePermissions } from '../contexts/PermissionsContext';

export function ExecutionProfilesHeaderActions() {
  const navigate = useNavigate();
  const { hasCapability } = usePermissions();

  const handleNewProfile = () => {
    navigate('/execution-profiles/new');
  };

  if (!hasCapability('execution_profile.manage')) {
    return null;
  }

  return (
    <Button variant="display" onClick={handleNewProfile}>
      <Plus className="mr-2 h-4 w-4" />
      New execution profile
    </Button>
  );
}
