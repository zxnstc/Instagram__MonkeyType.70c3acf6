# Copyright 2017-present, Facebook, Inc.
# All rights reserved.
"""
Sample code for MonkeyType demonstration exercise at PyCon 2018.

"""
from collections import Counter
from itertools import chain
from operator import attrgetter
from typing import Dict, List, Set

from models import (
    AggregatedItem,
    AggregatorInterface,
    CommentedEvent,
    EventType,
    FeedEntryId,
    FollowedEvent,
    LikedEvent,
    RepoInterface,
    User,
    UserId,
)


class CommentsAggregator(AggregatorInterface[CommentedEvent]):
    type = EventType.COMMENTED

    def __init__(self, repo: RepoInterface) -> None:
        self.events: List[CommentedEvent] = []
        self.user_ids: Set[UserId] = set()
        super().__init__(repo)

    def add(self, event):
        self.events.append(event)
        self.user_ids.add(event.commenter_id)

    def aggregate(self):
        users_by_id = self.repo.get_users_by_ids(self.user_ids)

        return [
            AggregatedItem(
                type=self.type,
                text=f"{users_by_id[e.commenter_id].name} commented on your post.",
                published=e.published,
            )
            for e in self.events
        ]


class LikesAggregator(AggregatorInterface[LikedEvent]):
    type = EventType.LIKED

    def __init__(self, repo: RepoInterface) -> None:
        self.events_by_feedentry_id: Dict[FeedEntryId, List[LikedEvent]] = {}
        self.user_ids: Set[UserId] = set()
        super().__init__(repo)

    def add(self, event):
        self.events_by_feedentry_id.setdefault(event.feedentry_id, []).append(event)
        self.user_ids.add(event.liker_id)

    def aggregate(self):
        feedentries_by_id = self.repo.get_feed_entries_by_ids(
            self.events_by_feedentry_id.keys()
        )
        users_by_id = self.repo.get_users_by_ids(self.user_ids)

        return [
            AggregatedItem(
                type=self.type,
                text=self._describe(events, feedentries_by_id[fid], users_by_id),
                published=max(e.published for e in events),
            )
            for fid, events in self.events_by_feedentry_id.items()
        ]

    def _describe(self, events, feedentry, users_by_id: Dict[UserId, User]):
        users = [users_by_id[e.liker_id].name for e in events]
        post_name = f'"{feedentry.caption}"'
        if len(users) == 1:
            return f"{users[0]} liked your post {post_name}."

        elif len(users) == 2:
            return f"{users[0]} and {users[1]} liked your post {post_name}."

        else:
            return (
                f"{users[0]}, {users[1]} and {len(users) - 2} others "
                f"liked your post {post_name}."
            )


class FollowersAggregator(AggregatorInterface[FollowedEvent]):
    type = EventType.FOLLOWED

    def __init__(self, repo: RepoInterface) -> None:
        self.events: List[FollowedEvent] = []
        self.user_ids: Set[UserId] = set()
        super().__init__(repo)

    def add(self, event):
        self.events.append(event)
        self.user_ids.add(event.follower_id)

    def aggregate(self):
        users_by_id = self.repo.get_users_by_ids(self.user_ids)

        return [
            AggregatedItem(
                type=self.type,
                text=f"{users_by_id[e.follower_id].name} started following you.",
                published=e.published,
            )
            for e in self.events
        ]


class Inbox:

    def __init__(self, user: User, repo: RepoInterface) -> None:
        self.user = user
        self.comments_aggregator = CommentsAggregator(repo)
        self.likes_aggregator = LikesAggregator(repo)
        self.followers_aggregator = FollowersAggregator(repo)

    def aggregate(self):
        # Retrieve events related to the user
        commented_events = self.repo.get_commented_events_for_user(self.user.id)
        liked_events = self.repo.get_liked_events_for_user(self.user.id)
        followed_events = self.repo.get_followed_events_for_user(self.user.id)

        # Add events to appropriate aggregators
        for event in commented_events:
            self.comments_aggregator.add(event)
        for event in liked_events:
            self.likes_aggregator.add(event)
        for event in followed_events:
            self.followers_aggregator.add(event)

        # Collect aggregated results
        return list(
            chain(
                self.comments_aggregator.aggregate(),
                self.likes_aggregator.aggregate(),
                self.followers_aggregator.aggregate(),
            )
        )

    def summarize(self):
        aggregated_items = self.aggregate()
        type_counts = Counter(item.type for item in aggregated_items)

        return ", ".join(
            f"{count} {self._pluralize(type.name.lower())}"
            for type, count in type_counts.items()
        )

    def _pluralize(self, count):
        return count + "s" if count > 1 else count
