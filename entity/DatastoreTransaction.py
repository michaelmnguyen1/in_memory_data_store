import json


class DatastoreTransaction:
    def __init__(self, transaction_id: str):
        self.transaction_datastore: {str, str} = {}
        self.transaction_id: str = transaction_id
        self.duplicate_key_committed_flag = False
        self.deleted_keys: [str] = []

    def put(self, key: str, value: json, all_keys_active_transactions: dict):
        self.transaction_datastore[key] = value
        # set of transactions that put the same key
        # master datastore already has "a" value "111"
        # master data store maintains a version #
        # open transaction 1
        # transaction 1 increment a counter
        # transaction 1 get "a"
        # transaction 1 put "a"  +1
        # open transaction 2
        # transaction 2 get "a"
        # transaction 2 put "a" +1
        # transaction 1 commit increment version #
        # transaction 2 commit => fails
        # assign version # per key

        # counter open transaction, read value from the master datastore, increment it, commit
        #  master db value is
        # counter open transaction,
        #     put its own value first,  500
        #     read value from the transaction datastore,
        #     increment it, commit
        #
        # detect any changes at all
        #
        # transaction 2 put "a" "y"
        # transaction 2 commit OK
        # transaction 3 put "b" "aaa"
        # same_key_active_transactions is a set of transactions for key "a"
        # same_key_active_transactions for key "a" has only transactions 1 and 2
        # same_key_active_transactions for key "b" has only transaction 3
        same_key_active_transactions:[DatastoreTransaction] = all_keys_active_transactions.get(key)
        if same_key_active_transactions is not None:
            same_key_active_transactions.add(self)
        else:
            same_key_active_transactions = {self}
            all_keys_active_transactions[key] = same_key_active_transactions

        # the code below is needed to handle the sequence where put is issued after delete
        if key in self.deleted_keys:
            self.deleted_keys.remove(key)

    def delete(self, datadstore: dict, key: str, all_keys_active_transactions: dict):
        if key not in self.transaction_datastore:
            return

        self.deleted_keys.append(key)
        self.transaction_datastore.pop(key)
        same_key_active_transactions: [DatastoreTransaction] = all_keys_active_transactions.get(key)
        # transactcion 1 delete  key "a"
        # transaction 2 put key "a" "x"
        # datastore_transactions contains transactions 1 and 2
        if same_key_active_transactions is not None:
            same_key_active_transactions.add(self)
        else:
            same_key_active_transactions = {self}
            all_keys_active_transactions[key] = same_key_active_transactions

    def get(self, datadstore: dict, key: str) -> json:
        # if key exists in self.transaction_datastore, that means transaction already set its value even
        # if None. So need to check if the key exists at all in self.transaction_datastore
        # put key None
        try:
            # If key does not exist in transaction_datastore, exception is raised and the code
            # in except is run
            return self.transaction_datastore[key]

        except Exception as exc:
            return datadstore.get(key)

    def commit(self, datadstore: dict, all_keys_active_transactions: dict):
        if self.duplicate_key_committed_flag:
            self.rollback(all_keys_active_transactions=all_keys_active_transactions)
            raise Exception("Duplicate key(s) with a committed concurrent transaction")

        # does not have deleted keys
        for key in self.transaction_datastore.keys():
            same_key_active_transactions: [DatastoreTransaction] = all_keys_active_transactions.get(key)
            if same_key_active_transactions is None:
                continue
            same_key_active_transactions.discard(self)
            if len(same_key_active_transactions) == 0:
                all_keys_active_transactions.pop(key)
                same_key_active_transactions = None
            else:
                for datastore_transaction in same_key_active_transactions:
                    datastore_transaction.duplicate_key_committed_flag = True

        for key in self.deleted_keys:
            same_key_active_transactions:[DatastoreTransaction] = all_keys_active_transactions.get(key)
            if same_key_active_transactions is None:
                continue
            same_key_active_transactions.discard(self)
            if len(same_key_active_transactions) == 0:
                all_keys_active_transactions.pop(key)
                same_key_active_transactions = None
            else:
                for datastore_transaction in same_key_active_transactions:
                    datastore_transaction.duplicate_key_committed_flag = True

        for key in self.transaction_datastore.keys():
            datadstore[key] = self.transaction_datastore[key]

        for key in self.deleted_keys:
            try:
                datadstore.pop(key)

            except Exception as exc:
                # deleted key does not exist in master datastore
                pass


        self.transaction_datastore = None
        self.deleted_keys = None

    def rollback(self, all_keys_active_transactions: dict):
        for key in self.transaction_datastore.keys():
            same_key_active_transactions: [DatastoreTransaction] = all_keys_active_transactions.get(key)
            if same_key_active_transactions is None:
                continue
            same_key_active_transactions.discard(self)
            if len(same_key_active_transactions) == 0:
                all_keys_active_transactions.pop(key)
                same_key_active_transactions = None

        self.transaction_datastore = None
        self.deleted_keys = None
