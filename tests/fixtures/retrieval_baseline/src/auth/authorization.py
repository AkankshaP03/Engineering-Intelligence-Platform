def authorize_repository(user_id, repository_id):
    """Check whether a user can access the requested repository."""
    return (user_id, repository_id) in repository_members
