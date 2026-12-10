def snapshot_repository(root):
    """Read bounded source files while staying inside the repository root."""
    reject_symlinks(root)
    enforce_file_size_limits(root)
